"""Ollama over its HTTP API (no SDK). Used when `llm.active: local`."""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

import requests

from app.llm.base import Completion, LLMClient, LLMError, Message, request_json


class OllamaClient(LLMClient):
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        name: str = "local",
        temperature: float = 0.5,
        max_tokens: int = 800,
        timeout_s: float = 30,
        retries: int = 1,
        session: Optional[requests.Session] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.temperature = temperature
        self.max_tokens = max_tokens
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
            "stream": False,
            "options": {"temperature": self.temperature, "num_predict": self.max_tokens},
        }
        info: dict[str, Any] = {}
        data = request_json(
            self._session, "POST", f"{self.base_url}/api/chat",
            provider=self.name, timeout=self.timeout_s, retries=self.retries,
            json=payload, sleep=self._sleep, info=info,
        )
        content = ((data.get("message") or {}).get("content") or "").strip()
        if not content:
            err = LLMError(self.name, "empty", f"done_reason={data.get('done_reason')}")
            err.attempts = info.get("attempts", 1)
            raise err
        return Completion(
            content,
            model=str(data.get("model") or self.model),
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
            attempts=info.get("attempts", 1),
        )

    def ping(self) -> bool:
        try:
            request_json(
                self._session, "GET", f"{self.base_url}/api/tags",
                provider=self.name, timeout=min(self.timeout_s, 10), retries=0, sleep=self._sleep,
            )
            return True
        except LLMError:
            return False
