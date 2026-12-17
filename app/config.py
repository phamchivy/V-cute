"""Application settings.

Two sources only:
- environment variables / `.env` (secrets, URLs, paths) via pydantic-settings;
- `config/models.yaml` (provider, model and retrieval knobs; no URLs or keys).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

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
    worker_threads: int = 8

    # Files and folders (relative paths are resolved from the working directory = repo root / /app)
    models_config_path: Path = Path("config/models.yaml")
    prompts_dir: Path = Path("config/prompts")
    embedding_model_path: Path = Path("models/bge-m3")
    embedding_device: str = "cpu"
    data_path: Path = Path("tests/fixtures/sample_products.json")
    chroma_path: Path = Path("data/chroma")
    state_db_path: Path = Path("state/state.db")

    # LLM providers (see config/models.yaml for model names and parameters)
    llm_active: str = ""  # overrides llm.active in models.yaml when set: glm | local
    glm_base_url: str = ""
    glm_api_key: str = ""
    glm_model: str = ""  # overrides llm.providers.glm.model when set
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""  # overrides llm.providers.local.model when set

    @property
    def models(self) -> dict[str, Any]:
        return load_models_config(str(self.models_config_path))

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
