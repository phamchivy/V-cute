"""OpenAI-compatible chat completions over plain HTTP: OpenRouter (home dev) and the GLM gateway (company).

Vendor differences live in config/models.yaml (`extra_body`, `extra_headers`, `ping_path`), not in code.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Optional

import requests

from app.llm.base import Completion, LLMClient, LLMError, Message, request_json

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_THINK_OPEN = re.compile(r"<think>.*\Z", re.DOTALL | re.IGNORECASE)  # cut off before </think>
_THINK_CLOSE = re.compile(r"\A.*?</think>", re.DOTALL | re.IGNORECASE)  # template ate the opening tag


def strip_thinking(text: str) -> str:
    """Remove reasoning that leaked into the answer text (thinking should be off, this is the safety net)."""
    text = _THINK.sub("", text or "")
    text = _THINK_CLOSE.sub("", text)
    return _THINK_OPEN.sub("", text).strip()


class OpenAICompatClient(LLMClient):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        name: str = "glm",
        temperature: float = 0.5,
        max_tokens: int = 1500,
        extra_body: Optional[dict[str, Any]] = None,
        extra_headers: Optional[dict[str, str]] = None,
        ping_path: str = "/models",
        timeout_s: float = 30,
        retries: int = 1,
        session: Optional[requests.Session] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._headers = {
            **{str(k): str(v) for k, v in (extra_headers or {}).items()},
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        self.ping_path = "/" + ping_path.lstrip("/")
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_body = dict(extra_body or {})
        self.timeout_s = timeout_s
        self.retries = retries
        self._session = session or requests.Session()
        self._sleep = sleep

    def chat(self, messages: list[Message]) -> str:
        return self.complete(messages).text

    def complete(self, messages: list[Message]) -> Completion:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            **self.extra_body,
        }
        info: dict[str, Any] = {}
        data = request_json(
            self._session, "POST", f"{self.base_url}/chat/completions",
            provider=self.name, timeout=self.timeout_s, retries=self.retries,
            json=payload, headers=self._headers, sleep=self._sleep, info=info,
        )
        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = strip_thinking(message.get("content") or "")
        if not content:
            finish = choices[0].get("finish_reason") if choices else None
            err = LLMError(self.name, "empty", f"finish_reason={finish}")
            err.attempts = info.get("attempts", 1)
            raise err
        usage = data.get("usage") or {}
        return Completion(
            content,
            model=str(data.get("model") or self.model),
            upstream=str(data.get("provider") or ""),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            attempts=info.get("attempts", 1),
        )

    def ping(self) -> bool:
        try:
            request_json(
                self._session, "GET", f"{self.base_url}{self.ping_path}",
                provider=self.name, timeout=min(self.timeout_s, 10), retries=0,
                headers=self._headers, sleep=self._sleep,
            )
            return True
        except LLMError:
            return False
