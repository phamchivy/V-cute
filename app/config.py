"""Application settings.

Two sources only:
- environment variables / `.env` (secrets, URLs, paths) via pydantic-settings;
- `config/models.yaml` (provider, model and retrieval knobs; no URLs or keys).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"
    # Salt for hashing sender ids in logs; set a random value in production.
    log_hash_salt: str = ""

    # Facebook Messenger
    fb_page_access_token: str = ""
    fb_verify_token: str = ""
    fb_app_secret: str = ""
    fb_app_id: str = ""
    fb_graph_api_url: str = "https://graph.facebook.com"
    fb_graph_api_version: str = "v19.0"

    # Conversation behaviour
    handoff_pause_minutes: int = 60
    # staff notifications (P1-6), optional: without both, no notification and the bot never says "đã báo"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_api_base: str = ""  # empty = https://api.telegram.org
    page_inbox_url: str = ""  # link to the Page inbox put in staff alerts (optional)
    notify_repeat_hours: float = 6.0  # order / wholesale / price alerts: at most once per customer and intent
    worker_threads: int = 8

    # Files and folders (relative paths are resolved from the working directory = repo root / /app)
    models_config_path: Path = Path("config/models.yaml")
    prompts_dir: Path = Path("config/prompts")
    price_sheet_path: Optional[Path] = None  # shop price / colour / stock sheet merged at ingest (P1-7), optional
    knowledge_dir: Path = Path("config/knowledge")  # P1-4 curated general knowledge
    shop_info_path: Path = Path("config/shop_info.md")  # optional (P0.6-5): warranty, returns, shipping, hotline ...
    embedding_model_path: Path = Path("models/bge-m3")
    embedding_device: str = "cpu"
    data_path: Path = Path("tests/fixtures/sample_products.json")
    chroma_path: Path = Path("data/chroma")
    state_db_path: Path = Path("state/state.db")

    # LLM providers (see config/models.yaml for model names and parameters)
    # Each openai_compat provider reads <ENV_PREFIX>_BASE_URL / _API_KEY / _MODEL (env_prefix in models.yaml).
    llm_active: str = ""  # overrides llm.active in models.yaml when set: openrouter | glm | local
    llm_router_mode: str = ""  # overrides llm.router.mode (auto | always | off), P1-2
    llm_answer_format: str = ""  # overrides llm.answer_format (json | text), P1-5
    glm_base_url: str = ""
    glm_api_key: str = ""
    glm_model: str = ""  # overrides llm.providers.glm.model when set
    openrouter_base_url: str = ""  # empty = llm.providers.openrouter.base_url
    openrouter_api_key: str = ""
    openrouter_model: str = ""  # overrides llm.providers.openrouter.model when set
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""  # overrides llm.providers.local.model when set

    @property
    def models(self) -> dict[str, Any]:
        return load_models_config(str(self.models_config_path))

    def provider_env(self, prefix: str, key: str) -> str:
        """`<prefix>_<key>` (e.g. OPENROUTER_API_KEY): a settings field if there is one, else the process env."""
        name = f"{prefix}_{key}".lower()
        value = getattr(self, name, None)
        if value is None:
            value = os.environ.get(name.upper(), "")
        return str(value or "")

    @property
    def graph_messages_url(self) -> str:
        return f"{self.fb_graph_api_url.rstrip('/')}/{self.fb_graph_api_version}/me/messages"


@lru_cache(maxsize=8)
def load_models_config(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at top level")
    return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
