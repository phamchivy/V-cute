"""Messenger webhook body -> typed events."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

TEXT = "text"
POSTBACK = "postback"
ATTACHMENT = "attachment"
ECHO = "echo"
OTHER = "other"


@dataclass(frozen=True)
class IncomingEvent:
    kind: str
    customer_id: str  # the customer's PSID (for echoes: the recipient of the page's message)
    page_id: str
    mid: str = ""
    text: str = ""
    payload: str = ""  # postback payload or quick-reply payload
    app_id: str = ""  # echoes only: app that sent the message
    metadata: str = ""  # echoes only: metadata we attached when sending
    timestamp: int = 0

    @property
    def dedup_key(self) -> str:
        if self.mid:
            return self.mid
        return f"{self.kind}:{self.customer_id}:{self.timestamp}:{self.payload or self.text}"


def parse_webhook(body: Any) -> Iterator[IncomingEvent]:
    """Yield message / postback / echo events; delivery, read and reaction events are skipped."""
    if not isinstance(body, dict) or body.get("object") != "page":
        return
    for entry in body.get("entry") or []:
        for m in entry.get("messaging") or []:
            sender = str((m.get("sender") or {}).get("id", ""))
            recipient = str((m.get("recipient") or {}).get("id", ""))
            ts = int(m.get("timestamp") or 0)
            if "message" in m:
                msg = m["message"] or {}
                mid = msg.get("mid", "")
                text = msg.get("text") or ""
                if msg.get("is_echo"):
                    yield IncomingEvent(ECHO, customer_id=recipient, page_id=sender, mid=mid, text=text,
                                        app_id=str(msg.get("app_id") or ""), metadata=msg.get("metadata") or "", timestamp=ts)
                elif msg.get("quick_reply"):
                    yield IncomingEvent(TEXT, customer_id=sender, page_id=recipient, mid=mid, text=text,
                                        payload=(msg["quick_reply"] or {}).get("payload", ""), timestamp=ts)
                elif text:
                    yield IncomingEvent(TEXT, customer_id=sender, page_id=recipient, mid=mid, text=text, timestamp=ts)
                elif msg.get("attachments"):
                    yield IncomingEvent(ATTACHMENT, customer_id=sender, page_id=recipient, mid=mid, timestamp=ts)
                else:
                    yield IncomingEvent(OTHER, customer_id=sender, page_id=recipient, mid=mid, timestamp=ts)
            elif "postback" in m:
                pb = m["postback"] or {}
                yield IncomingEvent(POSTBACK, customer_id=sender, page_id=recipient, mid=pb.get("mid", ""),
                                    text=pb.get("title") or "", payload=pb.get("payload") or "", timestamp=ts)
