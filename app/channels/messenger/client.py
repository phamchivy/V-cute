"""Facebook Send API client: retry on 429/5xx, split long messages, typing indicator."""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Optional

import requests

log = logging.getLogger(__name__)

MAX_MESSAGE_CHARS = 2000
# Attached to every message we send; Facebook returns it in the echo so we can tell our own
# echoes from admin replies sent from Page Inbox.
BOT_METADATA = "vcute_bot"


class SendError(Exception):
    pass


def split_message(text: str, limit: int = MAX_MESSAGE_CHARS) -> list[str]:
    """Split on paragraph, then line, sentence, word boundaries; hard cut only as last resort."""
    text = text.strip()
    chunks: list[str] = []
    while len(text) > limit:
        window = text[:limit]
        cut = -1
        for sep in ("\n\n", "\n", ". ", "! ", "? ", " "):
            pos = window.rfind(sep)
            if pos >= limit // 3:
                cut = pos + len(sep)
                break
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks


class MessengerClient:
    def __init__(
        self,
        page_access_token: str,
        messages_url: str,
        *,
        session: Optional[requests.Session] = None,
        timeout_s: float = 10,
        max_attempts: int = 3,
        backoff_s: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._token = page_access_token
        self.messages_url = messages_url
        self._session = session or requests.Session()
        self.timeout_s = timeout_s
        self.max_attempts = max_attempts
        self.backoff_s = backoff_s
        self._sleep = sleep

    def send_text(self, recipient_id: str, text: str, quick_replies: Optional[list[dict]] = None) -> list[str]:
        """Send `text` (split if > 2000 chars). Quick replies go on the last chunk. Returns message ids."""
        chunks = split_message(text)
        ids = []
        for i, chunk in enumerate(chunks):
            message: dict[str, Any] = {"text": chunk, "metadata": BOT_METADATA}
            if quick_replies and i == len(chunks) - 1:
                message["quick_replies"] = quick_replies
            data = self._post({"recipient": {"id": recipient_id}, "messaging_type": "RESPONSE", "message": message})
            ids.append(data.get("message_id", ""))
        return ids

    def typing(self, recipient_id: str, on: bool = True) -> bool:
        """Best effort: a failed typing indicator never blocks the answer."""
        try:
            self._post({"recipient": {"id": recipient_id}, "sender_action": "typing_on" if on else "typing_off"}, attempts=1)
            return True
        except SendError as exc:
            log.warning("typing indicator failed", extra={"error": str(exc)})
            return False

    def _post(self, payload: dict[str, Any], attempts: Optional[int] = None) -> dict[str, Any]:
        attempts = attempts or self.max_attempts
        error = "unknown"
        for attempt in range(1, attempts + 1):
            try:
                resp = self._session.post(
                    self.messages_url, params={"access_token": self._token}, json=payload, timeout=self.timeout_s
                )
            except requests.RequestException as exc:
                # never put the exception text in logs: it contains the URL with the access token
                error = type(exc).__name__
            else:
                if resp.status_code == 200:
                    try:
                        return resp.json()
                    except ValueError:
                        return {}
                error = f"http_{resp.status_code}: {resp.text[:200]}"
                if resp.status_code != 429 and resp.status_code < 500:
                    raise SendError(error)
            if attempt < attempts:
                log.warning("send api retry", extra={"attempt": attempt, "error": error.split(":")[0]})
                self._sleep(self.backoff_s * 2 ** (attempt - 1))
        raise SendError(error)
