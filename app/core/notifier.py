"""Telling staff that a customer needs them (P1-6), and saying only what is true about it.

Phase F: the bot answered "em đã báo nhân viên rồi" while nobody was told anything. Now:

- `Notifier.notify(alert)` returns True only when the alert was delivered;
- `NullNotifier` (no channel configured) never claims delivery;
- `TelegramNotifier` posts to a chat via the Bot API when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set;
- `handoff_text()` picks the customer wording from (delivered?, staff on shift?): "đã báo" only when both hold.

Staff hours and the hotline come from config/shop_info.md ("Nhân viên trực chat: 8h00 – 24h00", "Hotline: ...").
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

import requests

from app.data.attributes import fold

log = logging.getLogger(__name__)

VN_TZ = timezone(timedelta(hours=7))  # Asia/Ho_Chi_Minh, no daylight saving (no tzdata needed in the image)
DEFAULT_HOURS = (8, 24)
INTENT_LABELS = {"handoff": "Khách muốn gặp nhân viên", "order": "Khách muốn đặt hàng",
                 "wholesale": "Khách hỏi mua sỉ", "price": "Khách hỏi giá (chưa niêm yết)"}


@dataclass
class Alert:
    customer: str  # hashed PSID (never the raw id)
    intent: str  # handoff | order | wholesale | price
    question: str = ""
    profile: dict = field(default_factory=dict)
    products: list[str] = field(default_factory=list)  # names of the products in focus / shown
    history: list[tuple[str, str]] = field(default_factory=list)  # last messages, oldest first
    inbox_url: str = ""

    def text(self) -> str:
        lines = [f"[V-Cute] {INTENT_LABELS.get(self.intent, self.intent)}", f"Khách: {self.customer}"]
        if self.question:
            lines.append(f"Tin nhắn: {self.question}")
        if self.profile:
            lines.append("Nhu cầu: " + "; ".join(f"{k}={_value(v)}" for k, v in self.profile.items() if v not in (None, "", [])))
        if self.products:
            lines.append("Sản phẩm đang xem: " + "; ".join(self.products[:3]))
        if self.history:
            lines.append("Hội thoại gần nhất:")
            who = {"user": "Khách", "assistant": "Bot", "staff": "NV"}
            lines += [f"- {who.get(role, role)}: {_short(text)}" for role, text in self.history[-6:]]
        if self.inbox_url:
            lines.append(f"Hộp thư Page: {self.inbox_url}")
        return "\n".join(lines)


def _value(v) -> str:
    return ", ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)


def _short(text: str, limit: int = 160) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Notifier:
    name = "none"
    enabled = False

    def notify(self, alert: Alert) -> bool:
        """True only when the alert reached staff."""
        return False


class NullNotifier(Notifier):
    pass


class TelegramNotifier(Notifier):
    name = "telegram"
    enabled = True

    def __init__(self, token: str, chat_id: str, api_base: str = "https://api.telegram.org", timeout_s: float = 5.0,
                 session: Optional[requests.Session] = None):
        self._url = f"{api_base.rstrip('/')}/bot{token}/sendMessage"
        self.chat_id = chat_id
        self.timeout_s = timeout_s
        self._session = session or requests.Session()

    def notify(self, alert: Alert) -> bool:
        try:
            r = self._session.post(self._url, json={"chat_id": self.chat_id, "text": alert.text(),
                                                    "disable_web_page_preview": True}, timeout=self.timeout_s)
            ok = r.status_code == 200 and bool(r.json().get("ok"))
        except (requests.RequestException, ValueError) as exc:
            log.warning("staff notification failed", extra={"notifier": self.name, "error": type(exc).__name__})
            return False
        if not ok:  # never log the URL: it contains the bot token
            log.warning("staff notification refused", extra={"notifier": self.name, "status": r.status_code})
        return ok


def build_notifier(settings) -> Notifier:
    token, chat = getattr(settings, "telegram_bot_token", ""), getattr(settings, "telegram_chat_id", "")
    if token and chat:
        return TelegramNotifier(token, chat, getattr(settings, "telegram_api_base", "") or "https://api.telegram.org")
    return NullNotifier()


# -- staff hours and wording ---------------------------------------------------------------------------------------
_HOURS = re.compile(r"(\d{1,2})\s*h(?:\s*\d{2})?\s*(?:-|–|den|toi)\s*(\d{1,2})\s*h")
_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.]?\d){8,10}(?!\d)")


def staff_hours(shop_info: str) -> tuple[int, int]:
    """(start, end) hours from the "trực" line of the shop information, else 8–24."""
    for line in (shop_info or "").splitlines():
        f = fold(line)
        if "truc" in f or "gio lam" in f or "mo cua" in f:
            m = _HOURS.search(f.replace("**", ""))
            if m:
                start, end = int(m.group(1)), int(m.group(2))
                if 0 <= start < end <= 24:
                    return start, end
    return DEFAULT_HOURS


def hotline(shop_info: str) -> str:
    for line in (shop_info or "").splitlines():
        if "hotline" in fold(line):
            m = _PHONE.search(line.replace("**", ""))
            if m:
                return m.group(0).strip()
    return ""


def on_shift(now_ts: float, hours: tuple[int, int]) -> bool:
    local = datetime.fromtimestamp(now_ts, VN_TZ)
    return hours[0] <= local.hour + local.minute / 60 < hours[1]


def handoff_text(*, notified: bool, in_hours: bool, hours: tuple[int, int], phone: str, address: str = "anh/chị") -> str:
    """What the customer is told after asking for a person."""
    if not in_hours:
        text = (f"Dạ nhân viên shop trực từ {hours[0]}h sáng, sẽ phản hồi {address} ngay khi vào ca ạ.")
        if phone:
            text += f" Nếu cần gấp, {address} gọi hotline {phone} giúp em nha."
        return text
    if notified:
        return f"Dạ em đã báo nhân viên rồi ạ, {address} chờ chút nhân viên sẽ trả lời mình nha."
    return f"Dạ nhân viên sẽ đọc tin và trả lời {address} sớm nhất ạ. Em tạm dừng để nhân viên hỗ trợ mình nha."


def staff_note(*, notified: bool, in_hours: bool, address: str = "anh/chị") -> str:
    """Line added to an order / wholesale / price answer when staff were alerted."""
    if notified and in_hours:
        return f"Em đã báo nhân viên, nhân viên sẽ nhắn {address} sớm nha."
    return ""


RESUME_TEXT = "Dạ nhân viên chưa kịp phản hồi, em hỗ trợ {address} trước nha."
