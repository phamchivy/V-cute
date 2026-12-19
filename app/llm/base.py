"""LLM interface, typed errors and the shared HTTP call with timeout + retry."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

import requests

log = logging.getLogger(__name__)

Message = dict[str, str]  # {"role": "system"|"user"|"assistant", "content": "..."}

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class LLMError(Exception):
    """Any provider failure. The orchestrator turns it into a polite fallback message."""

    attempts = 1  # HTTP attempts made before giving up

    def __init__(self, provider: str, kind: str, detail: str = ""):
        self.provider = provider
        self.kind = kind
        self.detail = detail
        super().__init__(f"{provider}: {kind}" + (f" ({detail})" if detail else ""))


class LLMTimeout(LLMError):
    pass


@dataclass
class Completion:
    """One chat call: the text plus what the API reported about it."""

    text: str
    model: str = ""  # model id as returned by the API (the gateway may route to another model)
    upstream: str = ""  # who actually served the call, when the API says so (OpenRouter `provider`)
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    attempts: int = 1  # HTTP attempts (1 = no retry)


class LLMClient(ABC):
    name: str
    model: str

    @abstractmethod
    def chat(self, messages: list[Message]) -> str:
        """Return the assistant text, or raise LLMError."""

    def complete(self, messages: list[Message]) -> Completion:
        """Text plus usage. Providers that report usage override this; the default has none."""
        return Completion(self.chat(messages), model=self.model)

    @abstractmethod
    def ping(self) -> bool:
        """Cheap reachability check (no generation)."""


def request_json(
    session: requests.Session,
    method: str,
    url: str,
    *,
    provider: str,
    timeout: float,
    retries: int,
    json: Optional[dict[str, Any]] = None,
    headers: Optional[dict[str, str]] = None,
    sleep: Callable[[float], None] = time.sleep,
    backoff_s: float = 1.0,
    info: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """HTTP call with `retries` extra attempts on timeout, connection error, 429 and 5xx.

    `info`, when given, receives `attempts` (also on failure, where the raised LLMError carries it too).
    """
    info = {} if info is None else info
    attempts = retries + 1
    err: LLMError = LLMError(provider, "unknown")
    for attempt in range(1, attempts + 1):
        info["attempts"] = attempt
        try:
            resp = session.request(method, url, json=json, headers=headers, timeout=timeout)
        except requests.Timeout:
            err = LLMTimeout(provider, "timeout", f"no answer within {timeout:g}s")
        except requests.ConnectionError as exc:
            err = LLMError(provider, "connection", type(exc).__name__)
        else:
            if resp.status_code in RETRY_STATUS:
                err = LLMError(provider, f"http_{resp.status_code}", resp.text[:200])
            elif resp.status_code >= 400:
                err = LLMError(provider, f"http_{resp.status_code}", resp.text[:200])
                err.attempts = attempt
                raise err
            else:
                try:
                    return resp.json()
                except ValueError as exc:
                    err = LLMError(provider, "bad_response", "body is not JSON")
                    err.attempts = attempt
                    raise err from exc
        if attempt < attempts:
            log.warning("llm call failed, retrying", extra={"llm_provider": provider, "error": err.kind, "attempt": attempt})
            sleep(backoff_s * attempt)
    err.attempts = attempts
    raise err
