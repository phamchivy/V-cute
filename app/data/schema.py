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

from app.data import attributes as attr

# bump when the index metadata changes: the filtered retriever refuses older indexes ("re-run ingest")
INDEX_SCHEMA_VERSION = 3  # v3 (P1-0): "Loại" line in the document, cleaned names (app/data/hygiene.py)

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
    capacity: str = ""  # "Dung tích" (litres)
    load: str = ""  # "Sức chứa" (kg of luggage)
    warranty: str = ""
    description: str = ""
    url: str = ""
    family: str = ""  # product line shared by the size variants; derived from the id when empty
    in_stock: Optional[bool] = None  # from the shop's price sheet (P1-7); None = unknown, never claimed
    note: str = ""  # shop note from the price sheet ("về hàng cuối tháng")

    def stock_text(self) -> str:
        return "" if self.in_stock is None else ("còn hàng" if self.in_stock else "tạm hết hàng")

    def price_text(self) -> str:
        return attr.format_price(self.price)

    # -- normalised attributes used for filtering (app/data/attributes.py) --
    def size_inch(self) -> Optional[float]:
        return attr.size_inch(self.size)

    def weight_kg(self) -> Optional[float]:
        return attr.weight_kg(self.weight)

    def family_id(self) -> str:
        return self.family or attr.family_id(self.id, self.size_inch())

    def family_name(self) -> str:
        return attr.family_name(self.name)

    def category_group(self) -> str:
        return attr.category_group(self.category, self.name)

    def material_groups(self) -> set[str]:
        groups = attr.material_groups(self.category, self.material)
        if re.search(r"\b(?:khung nhom|nhom nguyen khoi)\b", attr.fold(self.name)):
            groups.add("nhom")  # "Vali Khung Nhôm TravelKing 8003": category "Vali Nhựa", material PC
        return groups

    def kind_label(self) -> str:
        """What the product is, stated plainly for the model (P1-0: the bot called a fabric suitcase "khung nhôm").

        Derived from the category and material groups only; '' for bags (their category says it already)."""
        group = self.category_group()
        mats = self.material_groups()
        if group == "phukien":
            return "phụ kiện vali (bán lẻ, không phải vali)"
        if group != "vali":
            return ""
        if re.search(r"\bnhom nguyen khoi\b", attr.fold(f"{self.name} {self.material}")):
            return "vali nhôm nguyên khối (vỏ bằng nhôm)"
        shell = " + ".join(attr.MATERIAL_LABELS[m].removeprefix("nhựa ") for m in attr.PLASTICS if m in mats)
        if "nhom" in mats:
            return "vali khung nhôm (viền khung bằng nhôm" + (f", vỏ nhựa {shell})" if shell else ")")
        if "vai" in mats:
            return "vali vải (không phải vali nhựa, không có khung nhôm)"
        if "nhua" in mats:
            return f"vali nhựa{' ' + shell if shell else ''} (không có khung nhôm)"
        return ""

    def to_document(self) -> str:
        """Vietnamese text used as retrieval document and as LLM context."""
        lines = [f"Tên sản phẩm: {self.name}"]
        if self.kind_label():
            lines.append(f"Loại: {self.kind_label()}")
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
        if self.capacity:
            lines.append(f"Dung tích: {self.capacity}")
        if self.load:
            lines.append(f"Sức chứa: {self.load}")
        if self.warranty:
            lines.append(f"Bảo hành: {self.warranty}")
        if self.stock_text():
            lines.append(f"Tình trạng: {self.stock_text()} (theo bảng của shop)")
        if self.note:
            lines.append(f"Ghi chú của shop: {self.note}")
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
        """Flat metadata for Chroma (str/int/float/bool only, no None).

        Display fields (enough to rebuild the Product) + normalised filter fields. Lists are joined with "|".
        """
        meta: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "subcategory": self.subcategory,
            "brand": self.brand,
            "size": self.size,
            "material": self.material,
            "colors": attr.join_list(self.colors),
            "features": attr.join_list(self.features),
            "dimensions": self.dimensions,
            "weight": self.weight,
            "capacity": self.capacity,
            "load": self.load,
            "warranty": self.warranty,
            "description": self.description,
            "url": self.url,
            # filter fields
            "family": self.family_id(),
            "family_name": self.family_name(),
            "category_group": self.category_group(),
            "materials": attr.join_list(sorted(self.material_groups())),
            "feature_keys": attr.join_list(sorted(attr.feature_keys(*self.features, self.name, self.subcategory))),
        }
        if self.price is not None:
            meta["price"] = self.price
        if self.size_inch() is not None:
            meta["size_inch"] = self.size_inch()
        if self.weight_kg() is not None:
            meta["weight_kg"] = self.weight_kg()
        if self.in_stock is not None:
            meta["in_stock"] = self.in_stock
        if self.note:
            meta["note"] = self.note
        return meta

    @classmethod
    def from_metadata(cls, meta: dict[str, Any]) -> "Product":
        fields = {k: v for k, v in meta.items() if k in cls.model_fields and k not in ("colors", "features")}
        return cls(**fields, colors=attr.split_list(meta.get("colors")), features=attr.split_list(meta.get("features")))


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


_CRAWLER_SIZE = re.compile(r"(\d{2}(?:[.,]\d)?)\s*(?:inch|icnh|inh|in\b|\"|″|′|'|”|’)", re.IGNORECASE)


def normalize_size(value: Any) -> str:
    """Crawler size cell -> 'N inch': '20’’', '24 icnh', '20' -> '20 inch'; anything else unchanged."""
    text = str(value or "").strip()
    m = _CRAWLER_SIZE.search(text) or re.fullmatch(r"(\d{2})", text)
    return f"{m.group(1)} inch" if m else text


def _site_categories(info: dict[str, Any]) -> tuple[str, str]:
    """(category, subcategory). The site breadcrumb ("Vali Nhựa > Vali Dây Khóa > Vali nhựa PP") is in
    Vietnamese: the most specific level is the category, the top level the subcategory. Older crawls only have
    the classifier's English keys ("plastic_suitcase")."""
    crumbs = [c.strip() for c in str(info.get("site_category") or "").split(">") if c.strip()]
    if not crumbs:
        return info.get("category", ""), info.get("subcategory", "")
    return crumbs[-1], (crumbs[0] if len(crumbs) > 1 else "")


def from_crawler_item(item: dict[str, Any]) -> list[Product]:
    """One crawler product (raw JSON) -> one Product per variant (as the crawler CSV does)."""
    info = item.get("product_info", {})
    spec = item.get("specifications", {})
    meta = item.get("metadata", {})
    variants = item.get("variants") or [{}]
    category, subcategory = _site_categories(info)
    base = {
        "name": info.get("name", ""),
        "category": category,
        "subcategory": subcategory,
        "brand": info.get("brand", ""),
        "material": spec.get("material", ""),
        "colors": _split_list(spec.get("color_options")),
        "features": _split_list(spec.get("features")),
        "warranty": spec.get("warranty", ""),
        "description": meta.get("description", ""),
        "url": meta.get("source_url", ""),
    }
    products = []
    for i, v in enumerate(variants, 1):
        pid = info.get("id", "")
        name = base["name"]
        size = normalize_size(v.get("size"))
        if len(variants) > 1:
            pid = f"{pid}_V{i}"
            if size:
                name = f"{name} ({size})"
        products.append(
            Product(
                **{**base, "name": name},
                id=pid,
                size=size,
                dimensions=v.get("dimensions", ""),
                weight=v.get("weight", ""),
                capacity=v.get("capacity", ""),
                load=v.get("load", ""),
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
