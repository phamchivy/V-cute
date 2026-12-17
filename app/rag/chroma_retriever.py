"""Chroma access shared by ingest (write) and the retriever (read)."""
from __future__ import annotations

from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings


def open_client(path: str | Path) -> "chromadb.ClientAPI":
    Path(path).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path), settings=ChromaSettings(anonymized_telemetry=False))
