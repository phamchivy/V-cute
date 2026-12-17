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
    assert cfg["llm"]["providers"]["local"]["type"] == "ollama"
    assert cfg["retrieval"]["top_k"] > 0
    assert 4 <= cfg["conversation"]["history_turns"] <= 6
    # no URLs or keys in the YAML
    text = Path("config/models.yaml").read_text(encoding="utf-8")
    assert "http" not in text and "sk-" not in text
