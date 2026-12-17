"""JSON logging to stdout (one object per line)."""
from __future__ import annotations

import hashlib
import json
import logging
import sys
from datetime import datetime, timezone

_RESERVED = set(vars(logging.LogRecord("x", 0, "", 0, "", (), None))) | {"message", "asctime"}
_NOISY = ("urllib3", "chromadb", "sentence_transformers", "httpx", "httpcore", "transformers", "werkzeug")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                out[key] = value
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if getattr(root, "_vcute_configured", False):
        root.setLevel(level.upper())
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for name in _NOISY:
        logging.getLogger(name).setLevel(logging.WARNING)
    root._vcute_configured = True  # type: ignore[attr-defined]


def hash_sender(sender_id: str, salt: str = "") -> str:
    """Stable short hash so logs can correlate a customer without storing the PSID."""
    return hashlib.sha256(f"{salt}:{sender_id}".encode()).hexdigest()[:12]
