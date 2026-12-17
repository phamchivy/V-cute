"""OpenAI-compatible chat completions over plain HTTP (used for GLM on the model-as-a-service gateway)."""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Optional

import requests

from app.llm.base import Completion, LLMClient, LLMError, Message, request_json

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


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
        timeout_s: float = 30,
        retries: int = 1,
        session: Optional[requests.Session] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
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
        content = _THINK.sub("", message.get("content") or "").strip()
        if not content:
            finish = choices[0].get("finish_reason") if choices else None
            err = LLMError(self.name, "empty", f"finish_reason={finish}")
            err.attempts = info.get("attempts", 1)
            raise err
        usage = data.get("usage") or {}
        return Completion(
            content,
            model=str(data.get("model") or self.model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            attempts=info.get("attempts", 1),
        )

    def ping(self) -> bool:
        try:
            request_json(
                self._session, "GET", f"{self.base_url}/models",
                provider=self.name, timeout=min(self.timeout_s, 10), retries=0,
                headers=self._headers, sleep=self._sleep,
            )
            return True
        except LLMError:
            return False
