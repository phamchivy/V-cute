"""Chroma access shared by ingest (write) and the retriever (read)."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.rag.retriever import RetrievedProduct, Retriever

log = logging.getLogger(__name__)


def open_client(path: str | Path) -> "chromadb.ClientAPI":
    Path(path).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path), settings=ChromaSettings(anonymized_telemetry=False))


class ChromaRetriever(Retriever):
    """Reads the collection built by `python -m pipelines.ingest`; queries with our own embeddings."""

    def __init__(self, path: str | Path, collection: str, embedder: Any):
        self.path = Path(path)
        self.collection_name = collection
        self.embedder = embedder
        self._collection = None
        self._count = 0
        self._lock = threading.Lock()
        self.last_error: Optional[str] = None

    def _open(self):
        with self._lock:
            if self._collection is None:
                if not self.path.exists():
                    raise FileNotFoundError(f"Chroma index not found at {self.path}; run `python -m pipelines.ingest`")
                collection = open_client(self.path).get_collection(self.collection_name, embedding_function=None)
                self._count = collection.count()
                self._collection = collection
            return self._collection

    def warmup(self) -> None:
        try:
            collection = self._open()
            self.embedder.load()
            expected = (collection.metadata or {}).get("embedding_dim")
            if expected and int(expected) != self.embedder.dim:
                raise ValueError(f"index built with dim {expected}, embedder has dim {self.embedder.dim}; re-run ingest")
            self.last_error = None
            log.info("retriever ready", extra={"collection": self.collection_name, "products": self._count})
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            raise

    def is_ready(self) -> bool:
        return self._collection is not None and self._count > 0 and bool(self.embedder.loaded) and self.last_error is None

    def search(self, query: str, k: int) -> list[RetrievedProduct]:
        collection = self._open()
        if self._count == 0:
            return []
        vector = self.embedder.encode([query])[0]
        res = collection.query(
            query_embeddings=[vector],
            n_results=min(k, self._count),
            include=["documents", "metadatas", "distances"],
        )
        out = []
        for pid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
            meta = dict(meta or {})
            out.append(RetrievedProduct(id=pid, name=str(meta.get("name", pid)), score=1.0 - float(dist), document=doc or "", metadata=meta))
        return out

    def status(self) -> dict[str, bool]:
        return {
            "index": self._collection is not None and self._count > 0 and self.last_error is None,
            "model": bool(self.embedder.loaded),
        }
