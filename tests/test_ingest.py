import os
from pathlib import Path

import pytest

from app.data.schema import INDEX_SCHEMA_VERSION
from app.rag.chroma_retriever import open_client
from pipelines.ingest import build_index


def _query(path, name, embedder, text, k=3):
    col = open_client(path).get_collection(name)
    res = col.query(query_embeddings=embedder.encode([text]), n_results=k, include=["metadatas", "distances"])
    return res["metadatas"][0], res["distances"][0]


def test_build_index_from_fixture(chroma_index, fake_embedder, products):
    path, name = chroma_index
    col = open_client(path).get_collection(name)
    assert col.count() == len(products)
    assert col.metadata["hnsw:space"] == "cosine"
    assert col.metadata["embedding_model"] == fake_embedder.name
    assert col.metadata["schema_version"] == INDEX_SCHEMA_VERSION
    meta = col.get(ids=["UZO-6101-20"])["metadatas"][0]
    assert meta["price"] == 790000 and meta["size_inch"] == 20 and meta["category_group"] == "vali"
    metas, dists = _query(path, name, fake_embedder, "balo laptop 15.6 inch")
    assert metas[0]["id"] == "MC-M602"
    assert 0 <= dists[0] < 1  # cosine distance


def test_rebuild_replaces_collection(chroma_index, fake_embedder, products):
    path, name = chroma_index
    assert build_index(products[:5], fake_embedder, path, name) == 5


def test_no_products(tmp_path, fake_embedder):
    with pytest.raises(ValueError):
        build_index([], fake_embedder, tmp_path / "c", "x")


@pytest.mark.model
@pytest.mark.skipif(not os.getenv("RUN_MODEL_TESTS"), reason="set RUN_MODEL_TESTS=1 to use real bge-m3")
def test_real_bge_m3(tmp_path, products):
    from app.rag.embedder import Embedder

    model_path = Path(os.getenv("EMBEDDING_MODEL_PATH", "models/bge-m3"))
    emb = Embedder(model_path)
    assert emb.dim == 1024
    build_index(products, emb, tmp_path / "chroma", "real")
    metas, _ = _query(tmp_path / "chroma", "real", emb, "vali nhua 20 inch co khoa TSA")
    assert any(m["size"] == "20 inch" and m["category"] == "Vali nhựa" for m in metas)
