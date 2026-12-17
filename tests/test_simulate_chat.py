"""scripts/simulate_chat.py against a real HTTP server (fake embedder + fake LLM): the 5-turn demo incl. handoff."""
import threading

import pytest
from werkzeug.serving import make_server

from app.main import create_app
from app.rag.filtered_retriever import FilteredRetriever
from app.services import build_services
from scripts import simulate_chat as sim
from tests.conftest import APP_SECRET
from tests.test_orchestrator import FakeLLM


@pytest.fixture
def live(settings, chroma_index, fake_embedder):
    sink = sim.Sink(0, settings.fb_graph_api_version)
    settings = settings.model_copy(update={"fb_graph_api_url": f"http://127.0.0.1:{sink.port}"})
    path, name = chroma_index
    services = build_services(settings, retriever=FilteredRetriever(path, name, fake_embedder), llm=FakeLLM())
    services.warmup()
    app = create_app(settings, services, warmup=False)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", sink, services
    server.shutdown()
    sink.server.shutdown()
    services.shutdown()


def test_demo_script_passes(live, capsys):
    url, sink, services = live
    assert sim.wait_ready(url, 10)
    chat = sim.Chat(url, APP_SECRET, "7000000000000001", sink, timeout=15, echo=True, quiet_wait=1.5)
    with open("scripts/demo_chat.txt", encoding="utf-8") as f:
        failures = sim.run(chat, f.readlines(), interactive=False)
    out = capsys.readouterr().out
    assert failures == 0, out
    assert "[expect silence: OK]" in out and out.count("[expect reply: OK]") == 4
    assert "shop gợi ý" in out  # product answers from the (fake) LLM reached the mock Send API


def test_wrong_secret_is_rejected(live, capsys):
    url, sink, _ = live
    chat = sim.Chat(url, "wrong-secret", "7000000000000002", sink, timeout=3, echo=False, quiet_wait=0.5)
    failures = sim.run(chat, ["xin chào\n"], interactive=False)
    assert failures == 1
    assert "HTTP 403" in capsys.readouterr().out
