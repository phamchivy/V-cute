"""Conversation state in SQLite (WAL): history, per-sender bot switch / pause, processed message ids.

Single process (gunicorn -w 1): one connection shared by the worker threads, serialised by a lock.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    sender TEXT NOT NULL,
    role   TEXT NOT NULL,          -- user | assistant | staff
    text   TEXT NOT NULL,
    ts     REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender, id);
CREATE TABLE IF NOT EXISTS senders (
    sender       TEXT PRIMARY KEY,
    bot_enabled  INTEGER NOT NULL DEFAULT 1,
    paused_until REAL,
    address      TEXT,             -- "anh" | "chị" once the customer identified themselves (P0.6-1)
    handoff_at   REAL,             -- the customer asked for a person (P1-6)
    staff_at     REAL              -- last reply from staff in the Page inbox (P1-6)
);
CREATE TABLE IF NOT EXISTS processed_mids (
    mid TEXT PRIMARY KEY,
    ts  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_state (  -- P1-1: app/core/conversation.py, one JSON document per sender
    sender  TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    updated REAL NOT NULL
);
"""


@dataclass(frozen=True)
class SenderState:
    bot_enabled: bool = True
    paused_until: Optional[float] = None
    handoff_at: Optional[float] = None
    staff_at: Optional[float] = None

    def handoff_unanswered(self, now: float) -> bool:
        """The hand-off pause ran out and no staff reply came after the customer asked (P1-6)."""
        return (self.handoff_at is not None and self.paused_until is not None and self.paused_until <= now
                and (self.staff_at is None or self.staff_at < self.handoff_at))

    def is_paused(self, now: float) -> bool:
        return self.paused_until is not None and self.paused_until > now


class StateStore:
    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(SCHEMA)
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(senders)")}
        for column in ("address TEXT", "handoff_at REAL", "staff_at REAL"):  # state.db from before P0.6 / P1-6
            if column.split()[0] not in columns:
                self._conn.execute(f"ALTER TABLE senders ADD COLUMN {column}")

    # -- dedup ---------------------------------------------------------------
    def mark_processed(self, mid: str) -> bool:
        """True the first time a message id is seen, False for every redelivery."""
        with self._lock:
            cur = self._conn.execute("INSERT OR IGNORE INTO processed_mids(mid, ts) VALUES (?, ?)", (mid, self._clock()))
            return cur.rowcount == 1

    def prune_mids(self, older_than_s: float = 7 * 24 * 3600) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM processed_mids WHERE ts < ?", (self._clock() - older_than_s,))
            return cur.rowcount

    # -- history -------------------------------------------------------------
    def add_message(self, sender: str, role: str, text: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO messages(sender, role, text, ts) VALUES (?, ?, ?, ?)", (sender, role, text, self._clock())
            )

    def recent_history(self, sender: str, turns: int) -> list[tuple[str, str]]:
        """Last `turns` exchanges (2 messages each), oldest first, as (role, text)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, text FROM messages WHERE sender = ? ORDER BY id DESC LIMIT ?", (sender, max(turns, 0) * 2)
            ).fetchall()
        return [(r, t) for r, t in reversed(rows)]

    # -- bot switch / handoff ---------------------------------------------------
    def get_sender(self, sender: str) -> SenderState:
        with self._lock:
            row = self._conn.execute("SELECT bot_enabled, paused_until, handoff_at, staff_at FROM senders WHERE sender = ?",
                                     (sender,)).fetchone()
        return SenderState(bool(row[0]), row[1], row[2], row[3]) if row else SenderState()

    def set_bot_enabled(self, sender: str, enabled: bool) -> None:
        self._upsert(sender, "bot_enabled = ?", (int(enabled),))

    def pause(self, sender: str, minutes: float) -> float:
        until = self._clock() + minutes * 60
        self._upsert(sender, "paused_until = ?", (until,))
        return until

    def mark_handoff(self, sender: str) -> None:
        self._upsert(sender, "handoff_at = ?", (self._clock(),))

    def mark_staff_reply(self, sender: str) -> None:
        self._upsert(sender, "staff_at = ?", (self._clock(),))

    def get_address(self, sender: str) -> str:
        """How the customer identified themselves ("anh" / "chị"), or ""."""
        with self._lock:
            row = self._conn.execute("SELECT address FROM senders WHERE sender = ?", (sender,)).fetchone()
        return (row[0] or "") if row else ""

    def set_address(self, sender: str, address: str) -> None:
        self._upsert(sender, "address = ?", (address or None,))

    # -- conversation state (P1-1) ---------------------------------------------
    def get_state(self, sender: str) -> dict:
        """The sender's conversation state as saved by `save_state` ({} when none or unreadable)."""
        with self._lock:
            row = self._conn.execute("SELECT data FROM conversation_state WHERE sender = ?", (sender,)).fetchone()
        if not row:
            return {}
        try:
            data = json.loads(row[0])
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def save_state(self, sender: str, data: dict) -> None:
        text = json.dumps(data, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO conversation_state(sender, data, updated) VALUES (?, ?, ?) "
                "ON CONFLICT(sender) DO UPDATE SET data = excluded.data, updated = excluded.updated",
                (sender, text, self._clock()),
            )

    def reset_state(self, sender: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM conversation_state WHERE sender = ?", (sender,))

    def resume(self, sender: str) -> None:
        self._upsert(sender, "bot_enabled = 1, paused_until = NULL, handoff_at = NULL", ())

    def _upsert(self, sender: str, assignments: str, params: tuple) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO senders(sender) VALUES (?) ON CONFLICT(sender) DO NOTHING", (sender,))
            self._conn.execute(f"UPDATE senders SET {assignments} WHERE sender = ?", (*params, sender))

    # -- ops -----------------------------------------------------------------
    def ping(self) -> bool:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def close(self) -> None:
        with self._lock:
            self._conn.close()
