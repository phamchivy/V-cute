"""Normalised product attributes, shared by ingest (index metadata) and the query parser (filters).

Everything is compared in "folded" form: lower case, no diacritics (unidecode), single spaces.
Folding loses meaning for some short Vietnamese words (đen/đến, đỏ/đó, bé/be, tìm/tím ...), so the
query parser only trusts those colour words when the text keeps its diacritics or says "màu ...".
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from unidecode import unidecode

CATEGORY_LABELS = {"vali": "vali", "balo": "balo", "tui": "túi", "phukien": "phụ kiện vali"}
MATERIAL_LABELS = {
    "nhua": "nhựa", "vai": "vải", "abs": "nhựa ABS", "pc": "nhựa PC", "pp": "nhựa PP", "da": "da",
    "nhom": "khung nhôm",
}
PLASTICS = ("abs", "pc", "pp")
FEATURE_LABELS = {
    "tsa": "khóa TSA",
    "laptop": "ngăn laptop",
    "usb": "cổng sạc USB",
    "chong soc": "chống sốc",
    "chong tham": "chống thấm",
    "mo rong": "mở rộng",
    "banh xe": "bánh xe",
}
FEATURE_PATTERNS = {
    "tsa": r"\btsa\b",
    "laptop": r"\blaptop\b|\bmay tinh\b|\bmacbook\b",
    "usb": r"\busb\b|\bcong sac\b",
    "chong soc": r"\bchong soc\b",
    "chong tham": r"\bchong (?:tham|nuoc)\b",
    "mo rong": r"\bmo rong\b",
    "banh xe": r"\bbanh xe\b|\bcan keo\b",
}
# colour key -> label shown to the LLM; keys are folded colour names
COLOR_LABELS = {
    "hong": "hồng", "den": "đen", "do": "đỏ", "trang": "trắng", "xam": "xám", "xanh": "xanh", "vang": "vàng",
    "nau": "nâu", "tim": "tím", "be": "be", "kem": "kem", "cam": "cam", "bac": "bạc", "ghi": "ghi",
    "hong phan": "hồng phấn", "hong canh sen": "hồng cánh sen", "do co": "đỏ cờ", "xam den": "xám đen",
    "xanh navy": "xanh navy", "xanh than": "xanh than", "xanh duong": "xanh dương", "xanh la": "xanh lá",
    "xanh reu": "xanh rêu", "xanh mint": "xanh mint", "xanh ngoc": "xanh ngọc",
    "hong pastel": "hồng pastel", "hong dao": "hồng đào", "do do": "đỏ đô", "do ruou": "đỏ rượu",
    "xam bac": "xám bạc", "trang kem": "trắng kem", "vang chanh": "vàng chanh",
}
COLOR_SYNONYMS = {
    "xanh navy": ("xanh than",), "xanh than": ("xanh navy",), "xam": ("ghi",),
    "xanh duong": ("xanh bien", "xanh nuoc bien"),
}

SIZE_RE = re.compile(r"(\d{2}(?:[.,]\d)?)\s*(?:inch(?:es)?|inc|icnh|inh|ich|in|\"|''|')(?![a-z])")
_NOT_ITEM_SIZE = re.compile(r"laptop|ipad|macbook|may tinh|tablet")
_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)[.,]?\s*(kg|gram|gr|g)\b")  # "2.kg" typo on the site
_FAMILY_NAME_RE = re.compile(r"\s*\(?\s*(?:size|cỡ|co)?\s*\d{2}(?:[.,]\d)?\s*(?:inch|in|\"|”)\s*\)?\s*$", re.IGNORECASE)


def fold(text: Optional[str]) -> str:
    """'Vali Nhựa  ĐEN' -> 'vali nhua den'."""
    return re.sub(r"\s+", " ", unidecode(text or "").lower()).strip()


def category_group(*texts: str) -> str:
    """Product category ('Vali nhựa', 'Túi xách', ...) -> 'vali' | 'balo' | 'tui' | 'phukien' | ''.

    Texts are tried in order; one that names several groups ("Balo - Túi", the site's top category) is skipped.
    Accessories ("Phụ Kiện Vali", "Bánh xe vali") are not suitcases.
    """
    for text in texts:
        t = fold(text)
        if re.search(r"\bphu kien\b", t):
            return "phukien"
        found = []
        if re.search(r"\bva ?l[iy]\b|\bvali", t):
            found.append("vali")
        if re.search(r"\bba ?lo\b|\bbalo", t):
            found.append("balo")
        if re.search(r"\btui\b", t):
            found.append("tui")
        if len(found) == 1:
            return found[0]
    return ""


def material_groups(category: str, material: str) -> set[str]:
    """{'nhua', 'abs', 'pc'} for 'Vali nhựa' / 'Nhựa ABS + PC'.

    The category wins over the material text: the site labels some PP suitcases "PP ( Polyester)", which is
    plastic, not fabric.
    """
    cat = fold(category)
    out = _material_groups(f"{cat} {fold(material)}")
    if re.search(r"\bnhua\b", cat):
        out.discard("vai")
    elif re.search(r"\bvai\b", cat):
        out -= {"nhua", *PLASTICS}
    if re.search(r"\bnhom\b", f"{cat} {fold(material)}"):
        out.add("nhom")
    return out


def _material_groups(t: str) -> set[str]:
    out = set()
    if re.search(r"\bnhua\b|polycarbonate", t):
        out.add("nhua")
    for plastic in PLASTICS:
        if re.search(rf"\b{plastic}\b", t):
            out.update({"nhua", plastic})
    if re.search(r"\bvai\b|polyester|nylon|canvas|oxford", t):
        out.add("vai")
    if re.search(r"\bda (?:pu|bo|that|tong hop)\b", t):
        out.add("da")
    return out


def feature_keys(*texts: str) -> set[str]:
    t = fold(" ".join(texts))
    return {key for key, pattern in FEATURE_PATTERNS.items() if re.search(pattern, t)}


def color_key(color: str) -> str:
    return fold(color)


def color_matches(query_key: str, product_key: str) -> bool:
    """'hong' matches 'hong pastel' and 'hong dao'; 'xanh navy' matches 'xanh than'; 'kem' matches 'trang kem'."""
    for q in (query_key, *COLOR_SYNONYMS.get(query_key, ())):
        if f" {q} " in f" {product_key} ":
            return True
    return False


def any_color_matches(query_keys: Iterable[str], product_colors: Iterable[str]) -> bool:
    product_keys = [color_key(c) for c in product_colors]
    return any(color_matches(q, p) for q in query_keys for p in product_keys)


def size_inch(size: str) -> Optional[float]:
    """'20 inch' -> 20.0; 'Laptop 15.6 inch' -> None (that is the laptop, not the item)."""
    t = fold(size)
    if _NOT_ITEM_SIZE.search(t):
        return None
    m = SIZE_RE.search(t)
    return float(m.group(1).replace(",", ".")) if m else None


def weight_kg(weight: str) -> Optional[float]:
    m = _WEIGHT_RE.search(fold(weight))
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    return value if m.group(2) == "kg" else value / 1000


def family_id(product_id: str, size: Optional[float]) -> str:
    """'HP-2103-20' (size 20) -> 'HP-2103'; crawler variants 'HP1_V2' -> 'HP1'; otherwise the id itself."""
    m = re.match(r"^(.+)_V\d+$", product_id)
    if m:
        return m.group(1)
    if size is not None:
        suffix = re.compile(rf"[-_ ]{int(size)}$")
        if size == int(size) and suffix.search(product_id):
            return suffix.sub("", product_id)
    return product_id


def family_name(name: str) -> str:
    """'Vali nhựa UZO 6101 size 20 inch' / 'Vali A (20 inch)' -> 'Vali nhựa UZO 6101' / 'Vali A'."""
    return _FAMILY_NAME_RE.sub("", name).strip() or name


def format_price(price: Optional[int]) -> str:
    if price is None:
        return "liên hệ"
    return f"{price:,}".replace(",", ".") + "đ"


def join_list(values: Iterable[str]) -> str:
    return "|".join(v for v in values if v)


def split_list(value: Optional[str]) -> list[str]:
    return [v for v in (value or "").split("|") if v]
