"""Customer and admin commands, tolerant to case, punctuation and missing diacritics."""
from __future__ import annotations

import re
from enum import Enum
from typing import Optional

from unidecode import unidecode


class Command(str, Enum):
    HANDOFF = "handoff"  # customer wants a human
    BOT_OFF = "bot_off"  # customer turns the bot off for themselves
    BOT_ON = "bot_on"  # customer turns it back on
    ADMIN_BOT_ON = "admin_bot_on"  # admin "#bot on" from Page Inbox


HANDOFF_PHRASES = (
    "gap nhan vien",
    "gap nguoi that",
    "gap tu van vien",
    "gap admin",
    "noi chuyen voi nhan vien",
    "chat voi nhan vien",
    "can nhan vien",
    "nhan vien tu van",
)
BOT_OFF_PHRASES = ("dung bot", "tat bot")
BOT_ON_PHRASES = ("bat bot", "mo bot", "bat lai bot")

PAYLOAD_COMMANDS = {"HANDOFF": Command.HANDOFF, "BOT_OFF": Command.BOT_OFF, "BOT_ON": Command.BOT_ON}


def normalize(text: str) -> str:
    """'Gặp   NHÂN viên!!' -> 'gap nhan vien'."""
    text = unidecode(text or "").lower()
    text = re.sub(r"[^a-z0-9#]+", " ", text)
    return " ".join(text.split())


def _contains(norm: str, phrases: tuple[str, ...]) -> bool:
    padded = f" {norm} "
    return any(f" {p} " in padded for p in phrases)


def parse_command(text: str, payload: str = "") -> Optional[Command]:
    if payload in PAYLOAD_COMMANDS:
        return PAYLOAD_COMMANDS[payload]
    norm = normalize(text)
    if not norm:
        return None
    if _contains(norm, BOT_OFF_PHRASES):
        return Command.BOT_OFF
    if _contains(norm, BOT_ON_PHRASES):
        return Command.BOT_ON
    if _contains(norm, HANDOFF_PHRASES):
        return Command.HANDOFF
    return None


def parse_admin_command(text: str) -> Optional[Command]:
    norm = normalize(text)
    if norm.startswith("#bot on") or norm.startswith("# bot on"):
        return Command.ADMIN_BOT_ON
    return None
