"""bge-m3 embedder loaded from a local path (no network)."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Sequence

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

log = logging.getLogger(__name__)


class Embedder:
    """Thread-safe lazy wrapper around SentenceTransformer."""

    def __init__(
        self,
        model_path: str | Path,
        device: str = "cpu",
        batch_size: int = 16,
        max_seq_length: int = 512,
        normalize: bool = True,
    ):
        self.model_path = Path(model_path)
        self.device = device
        self.batch_size = batch_size
        self.max_seq_length = max_seq_length
        self.normalize = normalize
        self._model = None
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self.model_path.name

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            if not (self.model_path / "config.json").exists():
                raise FileNotFoundError(f"Embedding model not found at {self.model_path} (EMBEDDING_MODEL_PATH)")
            from sentence_transformers import SentenceTransformer  # heavy import, keep lazy

            _quiet_progress_bars()

            log.info("loading embedding model", extra={"model_path": str(self.model_path), "device": self.device})
            model = SentenceTransformer(str(self.model_path), device=self.device)
            model.max_seq_length = self.max_seq_length
            self._model = model
            log.info("embedding model loaded", extra={"dim": _dimension(model)})

    @property
    def dim(self) -> int:
        self.load()
        return _dimension(self._model)

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        self.load()
        vectors = self._model.encode(
            list(texts),
            batch_size=self.batch_size,
            normalize_embeddings=self.normalize,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return vectors.tolist()


def _dimension(model) -> int:
    # sentence-transformers >= 6 renamed get_sentence_embedding_dimension -> get_embedding_dimension
    getter = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
    return int(getter())


def _quiet_progress_bars() -> None:
    try:
        from transformers.utils import logging as hf_logging

        hf_logging.disable_progress_bar()
    except Exception:  # pragma: no cover - cosmetic only
        pass
