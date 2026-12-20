"""Retriever interface used by the orchestrator."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from app.rag.query_parser import QueryConstraints


@dataclass(frozen=True)
class RetrievedProduct:
    id: str  # product id, or the product line (family) id when several sizes are grouped
    name: str
    score: float  # cosine similarity, higher is better
    document: str  # text given to the LLM
    metadata: dict[str, Any] = field(default_factory=dict)
    variant_ids: tuple[str, ...] = ()  # product ids in this entry (grouped size variants)

    @property
    def product_ids(self) -> tuple[str, ...]:
        return self.variant_ids or (self.id,)


@dataclass(frozen=True)
class SearchResult:
    products: list[RetrievedProduct]
    constraints: Optional[QueryConstraints] = None
    filtered: bool = False  # True when the constraints were applied as hard filters over the whole catalog
    matched: int = 0  # products (variants) that satisfy every filter
    relaxed: tuple[str, ...] = ()  # filters dropped because nothing matched them all
    complete: bool = False  # `products` contains every product line that satisfies the filters
    embed_ms: float = 0.0  # time spent embedding the query (part of the retrieval time)
    unpriced: bool = False  # the customer asked about price, but none of the candidate products has a price

    @property
    def product_ids(self) -> list[str]:
        return [pid for p in self.products for pid in p.product_ids]


class Retriever(ABC):
    @abstractmethod
    def search(self, query: str, k: int) -> list[RetrievedProduct]:
        ...

    def retrieve(self, query: str, k: int, constraints: Optional[QueryConstraints] = None) -> SearchResult:
        """Search with optional hard constraints. The default ignores them (`filtered=False`)."""
        return SearchResult(self.search(query, k), constraints=constraints)

    def get(self, product_id: str) -> Optional[RetrievedProduct]:
        """The catalog entry of a product or product-line id (referents, P1-1). Default: unsupported."""
        return None

    def find_code(self, code: str, category: Optional[str] = None) -> list[RetrievedProduct]:
        """Product lines whose name contains a model number (P1-1). Default: unsupported."""
        return []

    @abstractmethod
    def is_ready(self) -> bool:
        """Index opened and non-empty, embedding model loaded."""

    def warmup(self) -> None:
        """Load heavy resources ahead of the first request (optional)."""

    def status(self) -> dict[str, bool]:
        ready = self.is_ready()
        return {"index": ready, "model": ready}
