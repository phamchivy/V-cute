"""Retriever interface used by the orchestrator."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RetrievedProduct:
    id: str
    name: str
    score: float  # cosine similarity, higher is better
    document: str  # text given to the LLM
    metadata: dict[str, Any] = field(default_factory=dict)


class Retriever(ABC):
    @abstractmethod
    def search(self, query: str, k: int) -> list[RetrievedProduct]:
        ...

    @abstractmethod
    def is_ready(self) -> bool:
        """Index opened and non-empty, embedding model loaded."""

    def warmup(self) -> None:
        """Load heavy resources ahead of the first request (optional)."""

    def status(self) -> dict[str, bool]:
        ready = self.is_ready()
        return {"index": ready, "model": ready}
