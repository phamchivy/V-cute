"""Product schema: the contract between the crawler, ingest and the RAG layer.

`load_products()` accepts three formats:
- a JSON list of Product objects (the fixture format, and the target format for real data);
- the crawler's raw JSON (`all_products_*.json`, items with `product_info` / `specifications` / `variants`);
- the crawler's summary CSV (`products_summary_*.csv`).
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field
from unidecode import unidecode


class Product(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    category: str = ""
    subcategory: str = ""
    brand: str = ""
    size: str = ""
    material: str = ""
    colors: list[str] = Field(default_factory=list)
    price: Optional[int] = None  # VND; None = unknown ("liên hệ")
    features: list[str] = Field(default_factory=list)
    dimensions: str = ""
    weight: str = ""
    description: str = ""
    url: str = ""

    def price_text(self) -> str:
        if self.price is None:
            return "liên hệ"
        return f"{self.price:,}".replace(",", ".") + "đ"

    def to_document(self) -> str:
        """Vietnamese text used as retrieval document and as LLM context."""
        lines = [f"Tên sản phẩm: {self.name}"]
        category = self.category + (f" - {self.subcategory}" if self.subcategory else "")
        if category:
            lines.append(f"Danh mục: {category}")
        for label, value in (
            ("Thương hiệu", self.brand),
            ("Kích thước", self.size),
            ("Chất liệu", self.material),
            ("Màu sắc", ", ".join(self.colors)),
        ):
            if value:
                lines.append(f"{label}: {value}")
        lines.append(f"Giá: {self.price_text()}")
        if self.features:
            lines.append("Tính năng: " + "; ".join(self.features))
        if self.dimensions:
            lines.append(f"Kích thước chi tiết: {self.dimensions}")
        if self.weight:
            lines.append(f"Trọng lượng: {self.weight}")
        if self.description:
            lines.append(f"Mô tả: {self.description}")
        if self.url:
            lines.append(f"Link: {self.url}")
        return "\n".join(lines)

    def embedding_text(self) -> str:
        """Document plus an unaccented copy of the key fields: customers often type without diacritics."""
        key = " ".join(x for x in (self.name, self.category, self.subcategory, self.size, self.material) if x)
        return f"{self.to_document()}\n{unidecode(key)}"

    def to_metadata(self) -> dict[str, Any]:
        """Flat metadata for Chroma (str/int/float/bool only, no None)."""
        meta: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "subcategory": self.subcategory,
            "brand": self.brand,
            "size": self.size,
            "material": self.material,
            "colors": ", ".join(self.colors),
            "url": self.url,
        }
        if self.price is not None:
            meta["price"] = self.price
        return meta


def parse_price(value: Any) -> Optional[int]:
    """'1.290.000đ', '1,290,000 VND', 1290000 -> 1290000; '' / 'Liên hệ' -> None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    digits = re.sub(r"\D", "", str(value))
    return int(digits) if digits else None


def _split_list(value: Any, sep: str = "|") -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value).split(sep) if part.strip()]


def from_crawler_item(item: dict[str, Any]) -> list[Product]:
    """One crawler product (raw JSON) -> one Product per variant (as the crawler CSV does)."""
    info = item.get("product_info", {})
    spec = item.get("specifications", {})
    meta = item.get("metadata", {})
    variants = item.get("variants") or [{}]
    base = {
        "name": info.get("name", ""),
        "category": info.get("category", ""),
        "subcategory": info.get("subcategory", ""),
        "brand": info.get("brand", ""),
        "material": spec.get("material", ""),
        "colors": _split_list(spec.get("color_options")),
        "features": _split_list(spec.get("features")),
        "description": meta.get("description", ""),
        "url": meta.get("source_url", ""),
    }
    products = []
    for i, v in enumerate(variants, 1):
        pid = info.get("id", "")
        name = base["name"]
        if len(variants) > 1:
            pid = f"{pid}_V{i}"
            if v.get("size"):
                name = f"{name} ({v['size']})"
        products.append(
            Product(
                **{**base, "name": name},
                id=pid,
                size=v.get("size", ""),
                dimensions=v.get("dimensions", ""),
                weight=v.get("weight", ""),
                price=parse_price(v.get("price")),
            )
        )
    return products


def _from_crawler_csv_row(row: dict[str, str]) -> Product:
    return Product(
        id=row.get("ID", ""),
        name=row.get("Name", ""),
        category=row.get("Category", ""),
        subcategory=row.get("Subcategory", ""),
        material=row.get("Material", ""),
        size=row.get("Size", ""),
        dimensions=row.get("Dimensions", ""),
        weight=row.get("Weight", ""),
        features=_split_list(row.get("Features")),
        url=row.get("Source URL", ""),
    )


def load_products(path: str | Path) -> list[Product]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Product data not found: {path}")
    if path.suffix.lower() == ".csv":
        with open(path, encoding="utf-8", newline="") as f:
            products = [_from_crawler_csv_row(row) for row in csv.DictReader(f)]
    else:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "products" in data:
            data = data["products"]
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a JSON list of products")
        products = []
        for item in data:
            if "product_info" in item:
                products.extend(from_crawler_item(item))
            else:
                products.append(Product.model_validate(item))
    _check_ids(products, path)
    return products


def _check_ids(products: Iterable[Product], path: Path) -> None:
    seen: set[str] = set()
    for p in products:
        if not p.id:
            raise ValueError(f"{path}: product without id: {p.name!r}")
        if p.id in seen:
            raise ValueError(f"{path}: duplicate product id {p.id!r}")
        seen.add(p.id)
