"""Price / colour / stock sheet from the shop (P1-7), merged into the crawled catalog at ingest.

The site lists no prices ("Giá: liên hệ") and few colours. When the owner has them, they fill one sheet:

    sku,name,size,price,colors,in_stock,note
    ,Vali nhựa Hùng Phát 620,24 inch,1.290.000,"Đen, Xám",còn,
    HP_HP-620_V1,,,990000,,hết,về hàng cuối tháng

- a row is matched by `sku` (the catalog id, e.g. HP_HP-620_V1) or else by `name` (+ `size`): the name must match one
  product line (by its full name or its model number); without `size` the row applies to every size of that line;
- empty cells change nothing; `price` takes "1.290.000", "1290000", "1,29tr", "790k"; `in_stock` takes
  còn/có/yes/1/true or hết/không/no/0/false; `colors` is a list separated by "," ";" "/" or "|";
- rows that match nothing, or more than one line, are reported and skipped.

CSV (UTF-8, "," or ";") always works; XLSX needs `openpyxl` (pip install openpyxl), else export the sheet to CSV.

    python -m pipelines.price_sheet data/input/price_sheet.csv [--data products.json]   # dry run
    python -m pipelines.ingest --price-sheet data/input/price_sheet.csv                 # merge + index
"""
from __future__ import annotations

import csv
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

from app.data import attributes as attr
from app.data.attributes import fold
from app.data.schema import Product, load_products
from app.rag.query_parser import price_amounts

COLUMNS = ("sku", "name", "size", "price", "colors", "in_stock", "note")
_YES = {"con", "co", "yes", "y", "1", "true", "x", "con hang", "san"}
_NO = {"het", "khong", "no", "n", "0", "false", "het hang", "tam het"}


@dataclass
class SheetRow:
    line: int
    sku: str = ""
    name: str = ""
    size: str = ""
    price: Optional[int] = None
    colors: list[str] = field(default_factory=list)
    in_stock: Optional[bool] = None
    note: str = ""
    problems: list[str] = field(default_factory=list)

    def label(self) -> str:
        key = self.sku or " ".join(x for x in (self.name, self.size) if x)
        return f"dòng {self.line}: {key or '(trống)'}"


@dataclass
class MergeReport:
    updated: dict[str, list[str]] = field(default_factory=dict)  # product id -> fields set
    unmatched: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"{len(self.updated)} sản phẩm được cập nhật"]
        out += [f"  {pid}: {', '.join(fields)}" for pid, fields in sorted(self.updated.items())]
        for title, items in (("Không khớp sản phẩm nào", self.unmatched), ("Khớp nhiều dòng sản phẩm", self.ambiguous),
                             ("Giá trị không đọc được", self.invalid)):
            if items:
                out.append(f"{title} ({len(items)}):")
                out += [f"  {item}" for item in items]
        return out


# -- reading -------------------------------------------------------------------------------------------------------
def parse_price(text: str) -> Optional[int]:
    t = (text or "").strip()
    if not t:
        return None
    digits = re.sub(r"[.\s,₫đvnd]", "", t.lower())
    if digits.isdigit():
        value = int(digits)
        return value if value >= 1000 else None
    amounts = price_amounts(t)
    return amounts[0] if amounts else None


def parse_stock(text: str) -> Optional[bool]:
    t = fold(text or "").strip()
    if not t:
        return None
    if t in _YES:
        return True
    if t in _NO:
        return False
    raise ValueError(text)


def parse_colors(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[,;/|]", text or "") if c.strip()]


def _records(path: Path) -> list[dict[str, str]]:
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            import openpyxl  # optional dependency
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise SystemExit("XLSX cần openpyxl (pip install openpyxl), hoặc lưu bảng thành CSV") from exc
        sheet = openpyxl.load_workbook(path, read_only=True, data_only=True).active
        rows = [["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)]
    else:
        text = path.read_text(encoding="utf-8-sig")
        dialect = csv.Sniffer().sniff(text.splitlines()[0] if text else ",", delimiters=",;\t")
        rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return []
    header = [fold(h).strip().replace(" ", "_") for h in rows[0]]
    return [dict(zip(header, (c.strip() for c in row))) for row in rows[1:]]


def read_sheet(path: str | Path) -> list[SheetRow]:
    out = []
    for i, rec in enumerate(_records(Path(path)), start=2):
        if not any(rec.values()):
            continue
        row = SheetRow(i, rec.get("sku", ""), rec.get("name", ""), rec.get("size", ""), note=rec.get("note", ""),
                       colors=parse_colors(rec.get("colors", "")))
        if rec.get("price"):
            row.price = parse_price(rec["price"])
            if row.price is None:
                row.problems.append(f"giá '{rec['price']}'")
        try:
            row.in_stock = parse_stock(rec.get("in_stock", ""))
        except ValueError:
            row.problems.append(f"in_stock '{rec.get('in_stock')}'")
        out.append(row)
    return out


# -- matching ------------------------------------------------------------------------------------------------------
_CODE = re.compile(r"\b(?=[a-z-]*\d)[a-z0-9-]{3,}\b")


def _targets(row: SheetRow, products: Sequence[Product]) -> tuple[list[Product], str]:
    """(products the row applies to, problem) where problem is '' | 'unmatched' | 'ambiguous'."""
    if row.sku:
        hits = [p for p in products if p.id.lower() == row.sku.lower()]
        return (hits, "") if hits else ([], "unmatched")
    if not row.name:
        return [], "unmatched"
    name = fold(row.name)
    families: dict[str, list[Product]] = {}
    for p in products:
        families.setdefault(p.family_id(), []).append(p)
    exact = [f for f, items in families.items() if fold(items[0].family_name()) == name or fold(items[0].name) == name]
    if not exact:
        codes = _CODE.findall(name)
        words = set(re.findall(r"\w+", name)) - set(codes)
        exact = [f for f, items in families.items()
                 if codes and all(re.search(rf"(?<![\w-]){re.escape(c)}(?![\w])", fold(items[0].name)) for c in codes)
                 and words <= set(re.findall(r"\w+", fold(items[0].name)))]
    if not exact:
        return [], "unmatched"
    if len(exact) > 1:
        return [], "ambiguous"
    items = families[exact[0]]
    if row.size:
        inch = attr.size_inch(row.size)
        sized = [p for p in items if (inch is not None and p.size_inch() == inch) or fold(p.size) == fold(row.size)]
        return (sized, "") if sized else ([], "unmatched")
    return items, ""


def merge(products: Sequence[Product], rows: Sequence[SheetRow]) -> tuple[list[Product], MergeReport]:
    """Products with the sheet's values applied (new objects; the input is not changed)."""
    report = MergeReport()
    by_id = {p.id: p.model_copy(deep=True) for p in products}
    current = list(by_id.values())
    for row in rows:
        if row.problems:
            report.invalid.append(f"{row.label()}: " + ", ".join(row.problems))
        targets, problem = _targets(row, current)
        if problem == "unmatched":
            report.unmatched.append(row.label())
            continue
        if problem == "ambiguous":
            report.ambiguous.append(row.label())
            continue
        for p in targets:
            fields = []
            if row.price is not None:
                p.price = row.price
                fields.append("price")
            if row.colors:
                p.colors = list(row.colors)
                fields.append("colors")
            if row.in_stock is not None:
                p.in_stock = row.in_stock
                fields.append("in_stock")
            if row.note:
                p.note = row.note
                fields.append("note")
            if fields:
                report.updated.setdefault(p.id, [])
                report.updated[p.id] += [f for f in fields if f not in report.updated[p.id]]
    return [by_id[p.id] for p in products], report


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    from app.config import get_settings
    from app.data.hygiene import clean_products

    parser = argparse.ArgumentParser(description="Dry run: what the sheet would change, what does not match")
    parser.add_argument("sheet")
    parser.add_argument("--data", default=str(get_settings().data_path), help="product file (default DATA_PATH)")
    args = parser.parse_args(argv)
    products, _ = clean_products(load_products(args.data))  # the same catalog the ingest sees
    _, report = merge(products, read_sheet(args.sheet))
    print("\n".join(report.lines()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
