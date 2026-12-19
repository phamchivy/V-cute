from pathlib import Path

from app.config import Settings, load_models_config


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("FB_VERIFY_TOKEN", "abc")
    monkeypatch.setenv("HANDOFF_PAUSE_MINUTES", "15")
    monkeypatch.setenv("EMBEDDING_MODEL_PATH", "/models/bge-m3")
    s = Settings()
    assert s.fb_verify_token == "abc"
    assert s.handoff_pause_minutes == 15
    assert s.embedding_model_path == Path("/models/bge-m3")


def test_dotenv_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GLM_MODEL", raising=False)
    (tmp_path / ".env").write_text("GLM_MODEL=glm-test\n", encoding="utf-8")
    assert Settings().glm_model == "glm-test"


def test_graph_url():
    s = Settings(fb_graph_api_url="http://sink:9/", fb_graph_api_version="v19.0")
    assert s.graph_messages_url == "http://sink:9/v19.0/me/messages"


def test_models_yaml_shape():
    cfg = load_models_config("config/models.yaml")
    assert cfg["llm"]["active"] in cfg["llm"]["providers"]
    assert cfg["llm"]["providers"]["glm"]["type"] == "openai_compat"
    assert cfg["llm"]["providers"]["openrouter"]["type"] == "openai_compat"
    assert cfg["llm"]["providers"]["local"]["type"] == "ollama"
    assert cfg["retrieval"]["top_k"] > 0
    assert 4 <= cfg["conversation"]["history_turns"] <= 6
    # no keys in the YAML; URLs only as public provider `base_url` defaults
    text = Path("config/models.yaml").read_text(encoding="utf-8")
    assert "sk-" not in text and "api_key:" not in text
    for line in text.splitlines():
        if "http" in line.split("#")[0]:
            assert line.strip().startswith("base_url: https://"), line


def test_provider_env_reads_fields_then_process_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("ACME_API_KEY", "sk-acme")
    s = Settings()
    assert s.provider_env("OPENROUTER", "api_key") == "sk-or-test"
    assert s.provider_env("ACME", "api_key") == "sk-acme"  # no settings field: falls back to os.environ
    assert s.provider_env("ACME", "base_url") == ""
