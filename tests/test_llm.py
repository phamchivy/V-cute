import json

import pytest
import requests
import responses

from app.config import Settings, load_models_config
from app.llm.base import LLMError, LLMTimeout
from app.llm.factory import build_llm
from app.llm.ollama import OllamaClient
from app.llm.openai_compat import OpenAICompatClient

BASE = "http://gw.test/model-as-a-service/v1"
MSGS = [{"role": "user", "content": "Xin chào"}]


def _ok(content="Dạ chào bạn ạ", finish="stop"):
    return {"choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}]}


@pytest.fixture
def glm():
    return OpenAICompatClient(BASE, "sk-test", "glm-4.7-cc", extra_body={"chat_template_kwargs": {"enable_thinking": False}},
                              timeout_s=5, retries=1, sleep=lambda s: None)


@responses.activate
def test_glm_success_payload_and_headers(glm):
    responses.post(f"{BASE}/chat/completions", json=_ok())
    assert glm.chat(MSGS) == "Dạ chào bạn ạ"
    req = responses.calls[0].request
    body = json.loads(req.body)
    assert body["model"] == "glm-4.7-cc" and body["messages"] == MSGS
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert req.headers["Authorization"] == "Bearer sk-test"


@responses.activate
def test_glm_retries_once_then_succeeds(glm):
    responses.post(f"{BASE}/chat/completions", status=502, body="bad gateway")
    responses.post(f"{BASE}/chat/completions", json=_ok("ok"))
    assert glm.chat(MSGS) == "ok"
    assert len(responses.calls) == 2


@responses.activate
def test_glm_server_error_twice_raises(glm):
    responses.post(f"{BASE}/chat/completions", status=500)
    responses.post(f"{BASE}/chat/completions", status=500)
    with pytest.raises(LLMError) as exc:
        glm.chat(MSGS)
    assert exc.value.kind == "http_500" and exc.value.provider == "glm"
    assert len(responses.calls) == 2


@responses.activate
def test_glm_timeout_twice_raises_typed_timeout(glm):
    responses.post(f"{BASE}/chat/completions", body=requests.exceptions.ReadTimeout())
    responses.post(f"{BASE}/chat/completions", body=requests.exceptions.ReadTimeout())
    with pytest.raises(LLMTimeout):
        glm.chat(MSGS)
    assert len(responses.calls) == 2


@responses.activate
def test_glm_client_error_not_retried(glm):
    responses.post(f"{BASE}/chat/completions", status=401, json={"error": "bad key"})
    with pytest.raises(LLMError) as exc:
        glm.chat(MSGS)
    assert exc.value.kind == "http_401"
    assert len(responses.calls) == 1


@responses.activate
def test_glm_empty_content_when_reasoning_ate_budget(glm):
    data = _ok(content=None, finish="length")
    data["choices"][0]["message"]["reasoning_content"] = "thinking..."
    responses.post(f"{BASE}/chat/completions", json=data)
    with pytest.raises(LLMError) as exc:
        glm.chat(MSGS)
    assert exc.value.kind == "empty"


@responses.activate
def test_glm_strips_inline_think_block(glm):
    responses.post(f"{BASE}/chat/completions", json=_ok("<think>hmm</think>\nDạ có ạ"))
    assert glm.chat(MSGS) == "Dạ có ạ"


@responses.activate
def test_glm_ping(glm):
    responses.get(f"{BASE}/models", json={"data": []})
    assert glm.ping() is True
    responses.replace(responses.GET, f"{BASE}/models", status=503)
    assert glm.ping() is False


@responses.activate
def test_ollama_chat_and_retry_on_connection_error():
    responses.post("http://ollama:11434/api/chat", body=requests.exceptions.ConnectionError())
    responses.post("http://ollama:11434/api/chat", json={"message": {"role": "assistant", "content": "Chào bạn"}, "done": True})
    client = OllamaClient("http://ollama:11434/", "llama3:8b", sleep=lambda s: None)
    assert client.chat(MSGS) == "Chào bạn"
    body = json.loads(responses.calls[1].request.body)
    assert body["stream"] is False and body["model"] == "llama3:8b" and "num_predict" in body["options"]


@responses.activate
def test_glm_complete_reports_served_model_usage_and_attempts(glm):
    body = {**_ok("ok"), "model": "zai-org/glm-5.3-cc-hf-fp8-encrypt", "usage": {"prompt_tokens": 812, "completion_tokens": 95}}
    responses.post(f"{BASE}/chat/completions", status=503)
    responses.post(f"{BASE}/chat/completions", json=body)
    c = glm.complete(MSGS)
    assert (c.text, c.model, c.prompt_tokens, c.completion_tokens, c.attempts) == (
        "ok", "zai-org/glm-5.3-cc-hf-fp8-encrypt", 812, 95, 2)


@responses.activate
def test_glm_complete_without_usage(glm):
    responses.post(f"{BASE}/chat/completions", json=_ok("ok"))
    c = glm.complete(MSGS)
    assert (c.model, c.prompt_tokens, c.completion_tokens, c.attempts) == ("glm-4.7-cc", None, None, 1)


@responses.activate
def test_glm_error_carries_attempts(glm):
    responses.post(f"{BASE}/chat/completions", status=500)
    responses.post(f"{BASE}/chat/completions", status=500)
    with pytest.raises(LLMError) as exc:
        glm.complete(MSGS)
    assert exc.value.attempts == 2


@responses.activate
def test_ollama_complete_reports_usage():
    responses.post("http://ollama:11434/api/chat", json={"model": "llama3:8b", "message": {"content": "Chào"},
                                                         "prompt_eval_count": 50, "eval_count": 7, "done": True})
    c = OllamaClient("http://ollama:11434", "llama3:8b", sleep=lambda s: None).complete(MSGS)
    assert (c.text, c.model, c.prompt_tokens, c.completion_tokens, c.attempts) == ("Chào", "llama3:8b", 50, 7, 1)


def _settings(**kw):
    base = dict(glm_base_url=BASE, glm_api_key="sk-x", llm_active="", glm_model="", ollama_model="",
                openrouter_api_key="sk-or-x", openrouter_base_url="", openrouter_model="")
    base.update(kw)
    return Settings(_env_file=None, **base)


def test_factory_uses_yaml_active():
    cfg = load_models_config("config/models.yaml")
    llm = build_llm(_settings(), cfg)
    assert llm.name == cfg["llm"]["active"] == "openrouter"
    assert isinstance(llm, OpenAICompatClient)
    assert llm.model == cfg["llm"]["providers"]["openrouter"]["model"] == "qwen/qwen3-14b"
    assert llm.base_url == "https://openrouter.ai/api/v1"
    assert llm.timeout_s == cfg["llm"]["timeout_s"] and llm.retries == cfg["llm"]["retries"]


def test_factory_env_overrides():
    cfg = load_models_config("config/models.yaml")
    assert isinstance(build_llm(_settings(llm_active="local"), cfg), OllamaClient)
    assert build_llm(_settings(glm_model="glm-5.3"), cfg, name="glm").model == "glm-5.3"
    glm = build_llm(_settings(llm_active="glm"), cfg)
    assert glm.name == "glm" and glm.base_url == BASE
    assert glm.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert "reasoning" not in glm.extra_body
    custom = build_llm(_settings(openrouter_model="qwen/qwen3-32b", openrouter_base_url="http://proxy.test/v1"), cfg)
    assert (custom.model, custom.base_url) == ("qwen/qwen3-32b", "http://proxy.test/v1")


def test_factory_errors():
    cfg = load_models_config("config/models.yaml")
    with pytest.raises(ValueError, match="GLM_BASE_URL"):
        build_llm(_settings(glm_api_key=""), cfg, name="glm")
    with pytest.raises(ValueError, match="OPENROUTER_BASE_URL and OPENROUTER_API_KEY"):
        build_llm(_settings(openrouter_api_key=""), cfg)
    with pytest.raises(ValueError, match="unknown LLM provider"):
        build_llm(_settings(), cfg, name="nope")


# --- OpenRouter (same client, configured from config/models.yaml) ------------------------------------
OR_BASE = "https://openrouter.ai/api/v1"


@pytest.fixture
def openrouter():
    cfg = load_models_config("config/models.yaml")
    llm = build_llm(_settings(), cfg)
    llm._sleep = lambda s: None
    return llm


@responses.activate
def test_openrouter_payload_headers_and_upstream(openrouter):
    body = {**_ok("Dạ vali 20 inch hợp đi 2-3 ngày ạ"), "model": "qwen/qwen3-14b", "provider": "DeepInfra",
            "usage": {"prompt_tokens": 40, "completion_tokens": 12}}
    responses.post(f"{OR_BASE}/chat/completions", json=body)
    c = openrouter.complete(MSGS)
    assert (c.text, c.model, c.upstream, c.prompt_tokens) == ("Dạ vali 20 inch hợp đi 2-3 ngày ạ", "qwen/qwen3-14b", "DeepInfra", 40)
    req = responses.calls[0].request
    sent = json.loads(req.body)
    assert sent["model"] == "qwen/qwen3-14b"
    assert sent["reasoning"] == {"enabled": False}
    assert sent["provider"]["allow_fallbacks"] is True
    assert "chat_template_kwargs" not in sent
    assert req.headers["Authorization"] == "Bearer sk-or-x"
    assert req.headers["X-Title"] == "V-Cute"


@responses.activate
def test_openrouter_ping_uses_key_endpoint(openrouter):
    responses.get(f"{OR_BASE}/key", json={"data": {"label": "x"}})
    assert openrouter.ping() is True
    responses.replace(responses.GET, f"{OR_BASE}/key", status=401)
    assert openrouter.ping() is False


@responses.activate
def test_openrouter_no_upstream_field(openrouter):
    responses.post(f"{OR_BASE}/chat/completions", json=_ok("ok"))
    assert openrouter.complete(MSGS).upstream == ""


@pytest.mark.parametrize("raw, expected", [
    ("<think>a</think>Dạ có ạ", "Dạ có ạ"),
    ("<think>\n\n</think>\n\nDạ có ạ", "Dạ có ạ"),
    ("lý luận...</think>Dạ có ạ", "Dạ có ạ"),  # opening tag eaten by the chat template
    ("Dạ có ạ <think>còn nghĩ", "Dạ có ạ"),  # cut off while thinking
    ("Dạ có ạ", "Dạ có ạ"),
])
def test_strip_thinking(raw, expected):
    from app.llm.openai_compat import strip_thinking

    assert strip_thinking(raw) == expected


@responses.activate
def test_only_thinking_is_empty(openrouter):
    responses.post(f"{OR_BASE}/chat/completions", json=_ok("<think>chưa xong"))
    with pytest.raises(LLMError) as exc:
        openrouter.chat(MSGS)
    assert exc.value.kind == "empty"
