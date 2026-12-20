"""The only place that decides which LLM provider is used."""
from __future__ import annotations

from typing import Any, Optional

from app.config import Settings
from app.llm.base import LLMClient
from app.llm.ollama import OllamaClient
from app.llm.openai_compat import OpenAICompatClient


def build_llm(settings: Settings, models_cfg: Optional[dict[str, Any]] = None, name: Optional[str] = None,
              overrides: Optional[dict[str, Any]] = None) -> LLMClient:
    """Provider = `name` arg, else env LLM_ACTIVE, else `llm.active` in config/models.yaml.

    openai_compat providers are configured the same way, whatever the vendor:
      env_prefix     <P>_BASE_URL, <P>_API_KEY, <P>_MODEL come from env/.env (default prefix: the provider name)
      base_url       default when <P>_BASE_URL is empty (public endpoints only; keys never go in the YAML)
      extra_body     merged into every chat request (GLM: chat_template_kwargs; OpenRouter: reasoning, provider)
      extra_headers  sent with every request (OpenRouter: HTTP-Referer, X-Title)
      ping_path      GET path used by ping() (default /models)
    `overrides` (temperature, max_tokens, model) replace the provider's values: the intent router (P1-2) uses the
    same provider with temperature 0 and a short answer.
    """
    cfg = (models_cfg or settings.models)["llm"]
    name = name or settings.llm_active or cfg["active"]
    providers = cfg.get("providers", {})
    if name not in providers:
        raise ValueError(f"unknown LLM provider {name!r}; known: {sorted(providers)}")
    p = {**providers[name], **{k: v for k, v in (overrides or {}).items() if v not in (None, "")}}
    common = {
        "name": name,
        "temperature": p.get("temperature", 0.5),
        "max_tokens": p.get("max_tokens", 1000),
        "timeout_s": cfg.get("timeout_s", 30),
        "retries": cfg.get("retries", 1),
    }
    kind = p.get("type")
    if kind == "openai_compat":
        prefix = str(p.get("env_prefix") or name).upper()
        base_url = settings.provider_env(prefix, "base_url") or p.get("base_url", "")
        api_key = settings.provider_env(prefix, "api_key")
        if not base_url or not api_key:
            raise ValueError(f"provider {name!r} needs {prefix}_BASE_URL and {prefix}_API_KEY")
        return OpenAICompatClient(
            base_url, api_key, (overrides or {}).get("model") or settings.provider_env(prefix, "model") or p["model"],
            extra_body=p.get("extra_body"), extra_headers=p.get("extra_headers"),
            ping_path=p.get("ping_path", "/models"), **common,
        )
    if kind == "ollama":
        if not settings.ollama_base_url:
            raise ValueError(f"provider {name!r} needs OLLAMA_BASE_URL")
        return OllamaClient(settings.ollama_base_url, settings.ollama_model or p["model"], **common)
    raise ValueError(f"provider {name!r}: unknown type {kind!r}")
