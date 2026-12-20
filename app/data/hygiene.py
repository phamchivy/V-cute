"""Catalog clean-up applied by the ingest job (P1-0): one canonical display name and label per product line.

The crawl of hungphat-jsc.com has inconsistent labels that the bot repeated to customers (Phase F):
- brand field "Hùng Phát" on TravelKing / Marcello lines (the name says the brand);
- "Travelking" / "TravelKing", "Vali Khung Nhôm" / "Vali khung nhôm": several spellings of one name;
- "PP ( Polyester)" as the material of polypropylene (plastic) shells;
- spaces inside parentheses: "ABS ( Acrylonitrile ... )".

`clean_products()` returns the cleaned products and the list of changes (written to the P1-0 report and logged by
`python -m pipelines.ingest`). Facts are never invented: only spelling, casing and labels that contradict the
product's own name or category are changed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from app.data.attributes import fold
from app.data.schema import Product

# folded spelling -> display spelling; order matters for "hung phat"
BRANDS = {"travelking": "TravelKing", "travel king": "TravelKing", "uzo": "Uzo", "pika": "Pika",
          "marcello": "Marcello", "hung phat": "Hùng Phát", "startup": "StartUp"}
_BRAND_IN_NAME = re.compile(r"\b(travel ?king|uzo|pika|marcello|hung phat|startup)\b")
_PAREN_SPACES = re.compile(r"\(\s+|\s+\)")
_CHEMICAL = (
    (re.compile(r"acrylonitrin(?:e)?\s+butadien(?:e)?\s+styren(?:e)?", re.IGNORECASE), "Acrylonitrile Butadiene Styrene"),
)


@dataclass(frozen=True)
class Change:
    product_id: str
    field: str
    old: str
    new: str

    def line(self) -> str:
        return f"{self.product_id}: {self.field} \"{self.old}\" -> \"{self.new}\""


def brand_in_name(name: str) -> str:
    """Display spelling of the brand the product name states ('' when none)."""
    m = _BRAND_IN_NAME.search(fold(name))
    return BRANDS[m.group(1)] if m else ""


def canonical_name(name: str) -> str:
    """'Vali Khung Nhôm Travelking 8003' -> 'Vali khung nhôm TravelKing 8003';
    'Vali nhựa Travelking PP 866' -> 'Vali nhựa PP TravelKing 866'; 'Tay Kéo Vali' -> 'Tay kéo vali'."""
    out = name.split()
    if not out:
        return name
    out = [BRANDS.get(fold(w), w) if fold(w) in ("travelking", "uzo", "pika", "marcello", "startup") else w for w in out]
    # the descriptive words before the brand / model number are lower case ("Vali Trẻ Em" -> "Vali trẻ em")
    stop = len(out)
    for i in range(1, len(out)):
        word, pair = fold(out[i]), fold(" ".join(out[i:i + 2]))
        if word in BRANDS or pair == "hung phat" or re.search(r"\d", word) or word.startswith("("):
            stop = i
            break
    for i in range(1, stop):
        word = out[i]
        if not (word.isupper() and len(word) <= 4):  # keep "PP", "ABS", "PC"
            out[i] = word[:1].lower() + word[1:]
    text = " ".join(out)
    text = re.sub(r"^(Vali nhựa) (Hùng Phát|TravelKing) PP\b", r"\1 PP \2", text)
    return text


def canonical_material(material: str, name: str, category: str) -> str:
    text = _PAREN_SPACES.sub(lambda m: "(" if "(" in m.group(0) else ")", material).strip()
    for pattern, repl in _CHEMICAL:
        text = pattern.sub(repl, text)
    # polypropylene shells labelled "PP ( Polyester)" on the site: PP is plastic, not fabric
    if re.match(r"^PP\s*\(\s*polyester\s*\)$", text, re.IGNORECASE) and re.search(r"\bnhua\b", fold(f"{name} {category}")):
        text = "PP (Polypropylene)"
    return re.sub(r"\s{2,}", " ", text)


def clean_product(p: Product) -> tuple[Product, list[Change]]:
    updates: dict[str, str] = {}
    name = canonical_name(p.name)
    if name != p.name:
        updates["name"] = name
    brand = brand_in_name(name) or BRANDS.get(fold(p.brand), p.brand)
    if brand and brand != p.brand:
        updates["brand"] = brand
    material = canonical_material(p.material, name, p.category)
    if material != p.material:
        updates["material"] = material
    changes = [Change(p.id, k, str(getattr(p, k)), v) for k, v in updates.items()]
    return (p.model_copy(update=updates) if updates else p), changes


def clean_products(products: Iterable[Product]) -> tuple[list[Product], list[Change]]:
    out, changes = [], []
    for p in products:
        cleaned, found = clean_product(p)
        out.append(cleaned)
        changes.extend(found)
    return out, changes
