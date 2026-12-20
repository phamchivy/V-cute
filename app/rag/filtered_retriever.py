"""Hard filters from the question over the whole catalog, then bge-m3 ranking; size variants grouped per line.

The catalog (every product with its embedding and filter metadata) is read from the Chroma collection once.
Filtering and ranking happen in Python: the catalog of a shop is small (thousands of items at most).
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Optional

import numpy as np

from app.data import attributes as attr
from app.data.schema import INDEX_SCHEMA_VERSION, Product
from app.rag.chroma_retriever import open_client
from app.rag.query_parser import QueryConstraints
from app.rag.retriever import RetrievedProduct, Retriever, SearchResult

log = logging.getLogger(__name__)

# least important first: when nothing matches, drop one filter at a time in this order
RELAX_ORDER = ("colors", "features", "material", "size", "price", "category")


@dataclass(frozen=True)
class CatalogItem:
    product: Product
    family: str
    family_name: str
    category: str
    materials: frozenset[str]
    feature_keys: frozenset[str]
    size_inch: Optional[float]
    weight_kg: Optional[float]

    @property
    def price(self) -> Optional[int]:
        return self.product.price

    @classmethod
    def from_metadata(cls, meta: dict[str, Any]) -> "CatalogItem":
        product = Product.from_metadata(meta)
        return cls(
            product=product,
            family=str(meta.get("family") or product.family_id()),
            family_name=str(meta.get("family_name") or product.family_name()),
            category=str(meta.get("category_group", "")),
            materials=frozenset(attr.split_list(meta.get("materials"))),
            feature_keys=frozenset(attr.split_list(meta.get("feature_keys"))),
            size_inch=meta.get("size_inch"),
            weight_kg=meta.get("weight_kg"),
        )


def matches(item: CatalogItem, c: QueryConstraints, active: set[str]) -> bool:
    if "category" in active and item.category != c.category:
        return False
    if "material" in active and c.material not in item.materials:
        return False
    if "size" in active and (item.size_inch is None or abs(item.size_inch - c.size_inch) > 0.01):
        return False
    if "colors" in active and not attr.any_color_matches(c.colors, item.product.colors):
        return False
    if "features" in active and not all(f in item.feature_keys for f in c.features):
        return False
    if "price" in active:
        if item.price is None:
            return False
        if c.price_min is not None and item.price < c.price_min:
            return False
        if c.price_max is not None and item.price > c.price_max:
            return False
    return True


def _price_distance(item: CatalogItem, c: QueryConstraints) -> float:
    if item.price is None:
        return math.inf
    if c.price_max is not None and item.price > c.price_max:
        return item.price - c.price_max
    if c.price_min is not None and item.price < c.price_min:
        return c.price_min - item.price
    return 0.0


def group_document(items: list[CatalogItem]) -> str:
    """One context entry for several sizes of the same line, each size with its own price/size/weight/colours."""
    first = items[0].product
    if len(items) == 1:
        return first.to_document()
    products = [i.product for i in items]
    common = [f for f in first.features if all(f in p.features for p in products)]
    lines = [f"Tên sản phẩm: {items[0].family_name} (có {len(items)} size)"]
    if first.kind_label() and all(p.kind_label() == first.kind_label() for p in products):
        lines.append(f"Loại: {first.kind_label()}")
    if first.category:
        lines.append(f"Danh mục: {first.category}")
    if first.brand:
        lines.append(f"Thương hiệu: {first.brand}")
    if first.material and all(p.material == first.material for p in products):
        lines.append(f"Chất liệu: {first.material}")
    if common:
        lines.append("Tính năng chung: " + "; ".join(common))
    lines.append("Các size:")
    same_subcategory = all(p.subcategory == first.subcategory for p in products)
    for p in products:
        parts = []
        if p.subcategory and not same_subcategory:
            parts.append(p.subcategory)
        if p.material and p.material != first.material:
            parts.append(f"Chất liệu: {p.material}")
        parts.append(f"Giá: {p.price_text()}")
        if p.dimensions:
            parts.append(f"Kích thước chi tiết: {p.dimensions}")
        if p.weight:
            parts.append(f"Trọng lượng: {p.weight}")
        if p.capacity:
            parts.append(f"Dung tích: {p.capacity}")
        if p.load:
            parts.append(f"Sức chứa: {p.load}")
        if p.colors:
            parts.append("Màu sắc: " + ", ".join(p.colors))
        extra = [f for f in p.features if f not in common]
        if extra:
            parts.append("Tính năng riêng: " + ", ".join(extra))
        if p.stock_text():
            parts.append(f"Tình trạng: {p.stock_text()}")
        if p.note:
            parts.append(f"Ghi chú: {p.note}")
        if p.url:
            parts.append(f"Link: {p.url}")
        # no internal id here: the model copied "HP_8D7081BC" to a customer (Phase F)
        lines.append(f"- {p.size or p.name}: " + "; ".join(parts))
    if first.warranty:
        lines.append(f"Bảo hành: {first.warranty}")
    if first.description:
        lines.append(f"Mô tả: {first.description}")
    return "\n".join(lines)


class FilteredRetriever(Retriever):
    def __init__(self, path: str | Path, collection: str, embedder: Any):
        self.path = Path(path)
        self.collection_name = collection
        self.embedder = embedder
        self._items: Optional[list[CatalogItem]] = None
        self._matrix: Optional[np.ndarray] = None
        self._dim = 0
        self._lock = threading.Lock()
        self.last_error: Optional[str] = None

    # -- loading -----------------------------------------------------------------------------------------
    def _load(self) -> list[CatalogItem]:
        with self._lock:
            if self._items is None:
                if not self.path.exists():
                    raise FileNotFoundError(f"Chroma index not found at {self.path}; run `python -m pipelines.ingest`")
                collection = open_client(self.path).get_collection(self.collection_name, embedding_function=None)
                meta = collection.metadata or {}
                version = int(meta.get("schema_version", 1))
                if version < INDEX_SCHEMA_VERSION:
                    raise ValueError(f"index schema v{version} < v{INDEX_SCHEMA_VERSION}; re-run `python -m pipelines.ingest`")
                data = collection.get(include=["embeddings", "metadatas"])
                items = [CatalogItem.from_metadata(dict(m or {})) for m in data["metadatas"]]
                matrix = np.asarray(data["embeddings"], dtype=np.float32)
                if len(items):
                    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                    matrix = matrix / np.where(norms == 0, 1, norms)
                self._matrix = matrix
                self._items = items
                self._dim = int(meta.get("embedding_dim") or (matrix.shape[1] if len(items) else 0))
            return self._items

    def warmup(self) -> None:
        try:
            items = self._load()
            self.embedder.load()
            if self._dim and self._dim != self.embedder.dim:
                raise ValueError(f"index built with dim {self._dim}, embedder has dim {self.embedder.dim}; re-run ingest")
            self.last_error = None
            log.info("retriever ready", extra={"collection": self.collection_name, "products": len(items)})
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            raise

    def is_ready(self) -> bool:
        return bool(self._items) and bool(self.embedder.loaded) and self.last_error is None

    def status(self) -> dict[str, bool]:
        return {"index": bool(self._items) and self.last_error is None, "model": bool(self.embedder.loaded)}

    # -- search ------------------------------------------------------------------------------------------
    def search(self, query: str, k: int) -> list[RetrievedProduct]:
        return self.retrieve(query, k).products

    def retrieve(self, query: str, k: int, constraints: Optional[QueryConstraints] = None) -> SearchResult:
        items = self._load()
        c = constraints or QueryConstraints()
        if not items:
            return SearchResult([], constraints=c, filtered=True)
        t = time.perf_counter()
        vector = np.asarray(self.embedder.encode([query])[0], dtype=np.float32)
        embed_ms = (time.perf_counter() - t) * 1000
        vector = vector / (np.linalg.norm(vector) or 1.0)
        sims = self._matrix @ vector

        active = set(c.filters())
        unpriced = False
        if "price" in active or c.sort in ("price_asc", "price_desc"):
            # the real catalog has no prices ("Yêu cầu báo giá"): a price filter or sort would only exclude
            # everything and make the bot claim "nothing under X". Drop it and say prices are not listed.
            others = active - {"price"}
            if not any(item.price is not None for item in items if matches(item, c, others)):
                unpriced = True
                active = others
                c = replace(c, price_min=None, price_max=None,
                            sort=None if c.sort in ("price_asc", "price_desc") else c.sort)
        passing = [i for i, item in enumerate(items) if matches(item, c, active)]
        relaxed: tuple[str, ...] = ()
        if active and not passing:
            passing, relaxed = self._relax(items, c, active)

        families: dict[str, list[int]] = {}
        for i in passing:
            families.setdefault(items[i].family, []).append(i)
        ranked = sorted(families.values(), key=lambda members: self._rank_key(members, items, sims, c, relaxed))

        out = [self._entry(members, items, sims) for members in ranked[:k]]
        return SearchResult(
            out,
            constraints=c,
            filtered=True,
            matched=0 if relaxed else len(passing),
            relaxed=relaxed,
            complete=bool(active) and not relaxed and len(ranked) <= k,
            embed_ms=embed_ms,
            unpriced=unpriced,
        )

    @staticmethod
    def _entry(members: list[int], items: list[CatalogItem], sims: Optional[np.ndarray] = None) -> RetrievedProduct:
        members = sorted(members, key=lambda i: (items[i].size_inch or 0, items[i].price or 0))
        group = [items[i] for i in members]
        single = len(group) == 1
        return RetrievedProduct(
            id=group[0].product.id if single else group[0].family,
            name=group[0].product.name if single else group[0].family_name,
            score=float(max(sims[i] for i in members)) if sims is not None else 1.0,
            document=group_document(group),
            metadata={
                "family": group[0].family,
                "category": group[0].category,
                "materials": sorted(set().union(*(i.materials for i in group))),
                "variants": [{"id": i.product.id, "name": i.product.name, "price": i.price,
                              "size_inch": i.size_inch, "weight_kg": i.weight_kg, "family_name": i.family_name,
                              "material": "vai" if "vai" in i.materials else "nhua" if "nhua" in i.materials else ""}
                             for i in group],
            },
            variant_ids=tuple(item.product.id for item in group),
        )

    # -- lookups for referents (P1-1) ---------------------------------------------------------------------
    def get(self, product_id: str) -> Optional[RetrievedProduct]:
        """The catalog entry (whole product line) of a product or family id, or None."""
        items = self._load()
        hit = next((item.family for item in items if product_id in (item.family, item.product.id)), None)
        if hit is None:
            return None
        return self._entry([i for i, item in enumerate(items) if item.family == hit], items)

    def find_code(self, code: str, category: Optional[str] = None) -> list[RetrievedProduct]:
        """Product lines whose name contains the model number `code` ("620", "M602"), optionally in one category."""
        items = self._load()
        pattern = re.compile(rf"(?<![\w-]){re.escape(attr.fold(code))}(?![\w])")
        families: dict[str, list[int]] = {}
        for i, item in enumerate(items):
            if pattern.search(attr.fold(item.family_name)) and (not category or item.category == category):
                families.setdefault(item.family, []).append(i)
        return [self._entry(members, items) for members in families.values()]

    @staticmethod
    def _relax(items: list[CatalogItem], c: QueryConstraints, active: set[str]) -> tuple[list[int], tuple[str, ...]]:
        for name in RELAX_ORDER:
            if name in active:
                passing = [i for i, item in enumerate(items) if matches(item, c, active - {name})]
                if passing:
                    return passing, (name,)
        keep = active & {"category"}
        passing = [i for i, item in enumerate(items) if matches(item, c, keep)]
        if not passing:
            keep, passing = set(), list(range(len(items)))
        return passing, tuple(n for n in RELAX_ORDER if n in active - keep)

    @staticmethod
    def _rank_key(members: list[int], items: list[CatalogItem], sims: np.ndarray, c: QueryConstraints,
                  relaxed: tuple[str, ...]) -> tuple:
        # trip length (P0.6-3): a soft boost, never a filter: lines with a fitting size come first
        fit = 0
        if c.trip_sizes and c.size_inch is None and c.category in (None, "vali"):
            fit = 0 if any(items[i].size_inch in c.trip_sizes for i in members) else 1
        return (fit, *FilteredRetriever._base_rank_key(members, items, sims, c, relaxed))

    @staticmethod
    def _base_rank_key(members: list[int], items: list[CatalogItem], sims: np.ndarray, c: QueryConstraints,
                       relaxed: tuple[str, ...]) -> tuple:
        best = -float(max(sims[i] for i in members))
        if "price" in relaxed:
            return (min(_price_distance(items[i], c) for i in members), best)
        if "size" in relaxed and c.size_inch is not None:
            return (min(abs((items[i].size_inch or 99) - c.size_inch) for i in members), best)
        if c.sort == "price_asc":
            return (min(items[i].price if items[i].price is not None else math.inf for i in members), best)
        if c.sort == "price_desc":
            return (-max(items[i].price or 0 for i in members), best)
        if c.sort == "weight_asc":
            return (min(items[i].weight_kg if items[i].weight_kg is not None else math.inf for i in members), best)
        return (best,)
