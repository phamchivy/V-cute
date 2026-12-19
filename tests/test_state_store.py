import threading

from app.core.state_store import StateStore


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_wal_and_tables(tmp_path):
    store = StateStore(tmp_path / "s" / "state.db")
    mode = store._conn.execute("PRAGMA journal_mode").fetchone()[0]
    tables = {r[0] for r in store._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert mode == "wal"
    assert {"messages", "senders", "processed_mids"} <= tables


def test_mark_processed_once(tmp_path):
    store = StateStore(tmp_path / "state.db")
    assert store.mark_processed("m1") is True
    assert store.mark_processed("m1") is False
    assert store.mark_processed("m2") is True


def test_mark_processed_concurrent(tmp_path):
    store = StateStore(tmp_path / "state.db")
    results = []
    threads = [threading.Thread(target=lambda: results.append(store.mark_processed("same"))) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1


def test_dedup_survives_restart(tmp_path):
    StateStore(tmp_path / "state.db").mark_processed("m1")
    assert StateStore(tmp_path / "state.db").mark_processed("m1") is False


def test_history_last_turns_oldest_first(tmp_path):
    store = StateStore(tmp_path / "state.db")
    for i in range(6):
        store.add_message("u1", "user", f"q{i}")
        store.add_message("u1", "assistant", f"a{i}")
    store.add_message("u2", "user", "other")
    hist = store.recent_history("u1", turns=2)
    assert hist == [("user", "q4"), ("assistant", "a4"), ("user", "q5"), ("assistant", "a5")]
    assert store.recent_history("nobody", 5) == []


def test_pause_resume_enable(tmp_path):
    clock = Clock()
    store = StateStore(tmp_path / "state.db", clock=clock)
    assert store.get_sender("u1").bot_enabled and not store.get_sender("u1").is_paused(clock())
    until = store.pause("u1", minutes=30)
    assert until == 1000 + 1800 and store.get_sender("u1").is_paused(clock())
    clock.t += 1801
    assert not store.get_sender("u1").is_paused(clock())
    store.set_bot_enabled("u1", False)
    assert store.get_sender("u1").bot_enabled is False
    store.pause("u1", 10)
    store.resume("u1")
    state = store.get_sender("u1")
    assert state.bot_enabled and state.paused_until is None


def test_prune_mids(tmp_path):
    clock = Clock()
    store = StateStore(tmp_path / "state.db", clock=clock)
    store.mark_processed("old")
    clock.t += 8 * 24 * 3600
    store.mark_processed("new")
    assert store.prune_mids() == 1
    assert store.mark_processed("old") is True and store.mark_processed("new") is False


def test_address_per_sender_and_migration(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)  # a P0.5 state.db, without the address column
    old.executescript("CREATE TABLE senders (sender TEXT PRIMARY KEY, bot_enabled INTEGER NOT NULL DEFAULT 1, paused_until REAL);"
                      "INSERT INTO senders(sender) VALUES ('a');")
    old.close()
    s = StateStore(path)
    assert s.get_address("a") == "" and s.get_address("nobody") == ""
    s.set_address("a", "chị")
    s.set_address("b", "anh")
    assert (s.get_address("a"), s.get_address("b")) == ("chị", "anh")
    assert s.get_sender("a").bot_enabled  # other columns untouched
    s.close()
