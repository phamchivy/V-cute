import importlib.util
import json
import logging
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from app.logging_setup import JsonFormatter, hash_sender
from app.main import create_app
from app.rag.chroma_retriever import ChromaRetriever
from app.services import CachedPing, build_services
from tests.test_orchestrator import FakeLLM


@pytest.fixture
def ops(settings, chroma_index, fake_embedder):
    path, name = chroma_index
    llm = FakeLLM()
    services = build_services(settings, retriever=ChromaRetriever(path, name, fake_embedder), llm=llm)
    app = create_app(settings, services, warmup=False)
    yield app, services, llm
    services.shutdown()


def test_health_always_ok(ops):
    app, _, _ = ops
    assert app.test_client().get("/health").json == {"status": "ok"}


def test_ready_flips_after_warmup(ops):
    app, services, _ = ops
    r = app.test_client().get("/ready")
    assert r.status_code == 503 and r.json["checks"]["index"] is False
    services.warmup()
    r = app.test_client().get("/ready")
    assert r.status_code == 200, r.json
    assert r.json == {"status": "ready", "checks": {"index": True, "model": True, "llm": True, "state_db": True}}


def test_ready_503_when_llm_unreachable(ops):
    app, services, llm = ops
    services.warmup()
    llm.ping = lambda: False
    services.extras["llm_ping"] = CachedPing(llm)
    r = app.test_client().get("/ready")
    assert r.status_code == 503 and r.json["checks"]["llm"] is False


def test_ready_503_when_index_missing(settings, fake_embedder):
    services = build_services(settings, retriever=ChromaRetriever(settings.chroma_path / "nope", "x", fake_embedder), llm=FakeLLM())
    app = create_app(settings, services, warmup=False)
    services.warmup()  # logs the error, does not raise
    r = app.test_client().get("/ready")
    assert r.status_code == 503 and r.json["checks"]["index"] is False
    services.shutdown()


def test_cached_ping_ttl():
    calls = []
    llm = FakeLLM()
    llm.ping = lambda: calls.append(1) or True
    now = [0.0]
    ping = CachedPing(llm, ok_ttl_s=60, clock=lambda: now[0])
    assert ping() and ping() and len(calls) == 1
    now[0] = 61
    assert ping() and len(calls) == 2


def _load_gunicorn_conf():
    spec = importlib.util.spec_from_file_location("gunicorn_conf", "gunicorn.conf.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gunicorn_conf_single_worker_and_drain_on_exit(settings):
    conf = _load_gunicorn_conf()
    assert conf.workers == 1 and conf.threads == 8 and conf.worker_class == "gthread"
    done = []
    services = build_services(settings, handler=lambda ev: (time.sleep(0.2), done.append(ev)), llm=FakeLLM(),
                              retriever=ChromaRetriever(settings.chroma_path, "x", object()))
    app = create_app(settings, services, warmup=False)
    for i in range(3):
        services.dispatcher.submit("u1", i)

    class Worker:
        wsgi = app

    conf.worker_exit(None, Worker())  # what gunicorn calls on SIGTERM
    assert done == [0, 1, 2]


def test_json_log_line():
    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "event handled", (), None)
    record.mid = "m1"
    record.latency_ms = 12
    out = json.loads(JsonFormatter().format(record))
    assert out["msg"] == "event handled" and out["mid"] == "m1" and out["latency_ms"] == 12 and out["level"] == "INFO"
    h = hash_sender("2222222222222222", "salt")
    assert h == hash_sender("2222222222222222", "salt") and "2222" not in h and len(h) == 12


def test_dockerfile_and_compose_contract():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    for needle in ("ARG BASE_IMAGE=python:3.10-slim", "ARG PIP_INDEX_URL", "PYTHONUTF8=1", "USER app",
                   "HF_HUB_OFFLINE=1", "requirements.lock.txt", 'CMD ["gunicorn", "-c", "gunicorn.conf.py"'):
        assert needle in dockerfile
    assert f"python:{sys.version_info.major}.{sys.version_info.minor}-slim" in dockerfile  # same minor as dev
    compose = yaml.safe_load(Path("docker-compose.yml").read_text(encoding="utf-8"))
    svc = compose["services"]
    assert set(svc) == {"app", "ingest", "tunnel", "ollama"}
    assert "profiles" not in svc["app"] and svc["ingest"]["profiles"] == ["tools"]
    assert svc["tunnel"]["profiles"] == ["deploy"] and svc["ollama"]["profiles"] == ["local"]
    assert "./models:/app/models:ro" in svc["app"]["volumes"] and "./state:/app/state" in svc["app"]["volumes"]
    assert "healthcheck" in svc["app"]
    ignore = Path(".dockerignore").read_text(encoding="utf-8").split()
    assert {"models/", "data/", "state/", ".env"} <= set(ignore)


def test_gunicorn_logconfig_is_accepted_by_gunicorn():
    from gunicorn.config import Config
    from gunicorn.glogging import Logger

    conf = _load_gunicorn_conf()
    cfg = Config()
    cfg.set("logconfig_dict", conf.logconfig_dict)
    Logger(cfg)  # raises "Unable to configure root logger" on a bad dict (seen in the first container run)
