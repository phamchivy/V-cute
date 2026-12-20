from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Sequence

import pytest
from unidecode import unidecode

FIXTURES = Path(__file__).parent / "fixtures"


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder (no model download, ~ms per call).

    Tokens are lower-cased and stripped of diacritics, so lexical overlap drives similarity.
    """

    name = "fake-hash-embedder"

    def __init__(self, dim: int = 512):
        self._dim = dim
        self.loaded = True
        self.calls = 0

    @property
    def dim(self) -> int:
        return self._dim

    def load(self) -> None:
        pass

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        out = []
        for text in texts:
            vec = [0.0] * self._dim
            for tok in re.findall(r"[a-z0-9]+", unidecode(text).lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self._dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def products_path() -> Path:
    return FIXTURES / "sample_products.json"


@pytest.fixture
def products(products_path):
    from app.data.schema import load_products

    return load_products(products_path)


@pytest.fixture
def chroma_index(tmp_path, products, fake_embedder):
    """Chroma index built from the fixture with the fake embedder. Returns (path, collection name)."""
    from pipelines.ingest import build_index

    path = tmp_path / "chroma"
    build_index(products, fake_embedder, path, "test_products")
    return path, "test_products"


# --- Messenger helpers -------------------------------------------------------------------------
APP_SECRET = "test-app-secret"
GRAPH_URL = "http://graph.test"
SEND_URL = f"{GRAPH_URL}/v19.0/me/messages"
CUSTOMER = "2222222222222222"
PAGE = "111111111111111"


def sign(raw: bytes, secret: str = APP_SECRET) -> str:
    import hmac

    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def load_payload(name: str) -> dict:
    import json

    return json.loads((FIXTURES / "fb_payloads" / name).read_text(encoding="utf-8"))


def post_event(client, body: dict, signature: str | None = None):
    import json

    raw = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Hub-Signature-256": signature or sign(raw)}
    return client.post("/webhook", data=raw, headers=headers)


@pytest.fixture
def settings(tmp_path):
    from app.config import Settings

    return Settings(
        _env_file=None,
        fb_app_secret=APP_SECRET,
        fb_verify_token="verify-me",
        fb_page_access_token="PAGE_TOKEN",
        fb_app_id="1000000000000001",
        fb_graph_api_url=GRAPH_URL,
        state_db_path=tmp_path / "state" / "state.db",
        chroma_path=tmp_path / "chroma",
        log_hash_salt="test",
        handoff_pause_minutes=30,
        glm_base_url="http://llm.test/v1",
        glm_api_key="sk-test",
        openrouter_api_key="sk-or-test",
        llm_router_mode="off",
        llm_answer_format="text",  # the fake LLMs answer in prose; structured answers are tested in test_structured.py  # the fake LLMs answer product prompts only; router tests enable it themselves
    )
