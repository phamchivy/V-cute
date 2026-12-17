"""The only place that decides which LLM provider is used."""
from __future__ import annotations

from typing import Any, Optional

from app.config import Settings
from app.llm.base import LLMClient
from app.llm.ollama import OllamaClient
from app.llm.openai_compat import OpenAICompatClient


def build_llm(settings: Settings, models_cfg: Optional[dict[str, Any]] = None, name: Optional[str] = None) -> LLMClient:
    """Provider = `name` arg, else env LLM_ACTIVE, else `llm.active` in config/models.yaml."""
    cfg = (models_cfg or settings.models)["llm"]
    name = name or settings.llm_active or cfg["active"]
    providers = cfg.get("providers", {})
    if name not in providers:
        raise ValueError(f"unknown LLM provider {name!r}; known: {sorted(providers)}")
    p = providers[name]
    common = {
        "name": name,
        "temperature": p.get("temperature", 0.5),
        "max_tokens": p.get("max_tokens", 1000),
        "timeout_s": cfg.get("timeout_s", 30),
        "retries": cfg.get("retries", 1),
    }
    kind = p.get("type")
    if kind == "openai_compat":
        if not settings.glm_base_url or not settings.glm_api_key:
            raise ValueError(f"provider {name!r} needs GLM_BASE_URL and GLM_API_KEY")
        return OpenAICompatClient(
            settings.glm_base_url, settings.glm_api_key, settings.glm_model or p["model"],
            extra_body=p.get("extra_body"), **common,
        )
    if kind == "ollama":
        if not settings.ollama_base_url:
            raise ValueError(f"provider {name!r} needs OLLAMA_BASE_URL")
        return OllamaClient(settings.ollama_base_url, settings.ollama_model or p["model"], **common)
    raise ValueError(f"provider {name!r}: unknown type {kind!r}")
