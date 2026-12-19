"""Rule-based extraction of hard constraints from a customer message (no LLM call).

    parse("vali nhựa 24 inch màu hồng dưới 1tr5")
    -> QueryConstraints(category='vali', material='nhua', size_inch=24.0, colors=('hong',), price_max=1500000)

`parse_conversation()` also looks at the previous user turns, so follow-ups ("cái đó còn màu đen không?",
"mẫu rẻ nhất trong đó?") keep the category / size / price of the question they follow.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Any, Optional, Sequence

from app.data import attributes as attr
from app.data.attributes import fold

SORT_LABELS = {"price_asc": "giá tăng dần", "price_desc": "giá giảm dần", "weight_asc": "trọng lượng tăng dần"}
SORT_FIRST = {"price_asc": "rẻ nhất", "price_desc": "đắt nhất", "weight_asc": "nhẹ nhất"}
FILTER_LABELS = {
    "category": "loại sản phẩm", "material": "chất liệu", "size": "size", "colors": "màu",
    "features": "tính năng", "price": "giá",
}
APPROX_TOLERANCE = 1.1  # "tầm 1 triệu" accepts up to 1.1 triệu


@dataclass(frozen=True)
class QueryConstraints:
    category: Optional[str] = None  # vali | balo | tui | phukien
    material: Optional[str] = None  # nhua | vai | abs | pc | pp | da | nhom
    size_inch: Optional[float] = None
    colors: tuple[str, ...] = ()  # folded colour keys, any of them
    features: tuple[str, ...] = ()  # all of them
    price_min: Optional[int] = None
    price_max: Optional[int] = None
    sort: Optional[str] = None  # price_asc | price_desc | weight_asc
    size_cmp: Optional[str] = None  # larger | smaller ("còn size lớn hơn không?")
    trip_sizes: tuple[float, ...] = ()  # sizes that fit the trip length (soft ranking, not a filter)
    trip: str = ""  # Vietnamese label of the trip length, for the prompt ("dài ngày (trên 1 tuần)")

    def filters(self) -> tuple[str, ...]:
        """Names of the hard filters that are set, in a fixed order."""
        out = []
        if self.category:
            out.append("category")
        if self.material:
            out.append("material")
        if self.size_inch is not None:
            out.append("size")
        if self.colors:
            out.append("colors")
        if self.features:
            out.append("features")
        if self.price_min is not None or self.price_max is not None:
            out.append("price")
        return tuple(out)

    def is_empty(self) -> bool:
        return not self.filters() and not self.sort and not self.size_cmp and not self.trip_sizes

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, (), "")}

    def describe(self) -> str:
        """Vietnamese description of the filters, for the prompt: 'vali nhựa, size 20 inch, giá dưới 800.000đ'."""
        parts = []
        if self.category:
            item = attr.CATEGORY_LABELS[self.category]
            if self.material:
                item += " " + attr.MATERIAL_LABELS[self.material]
            parts.append(item)
        elif self.material:
            parts.append("chất liệu " + attr.MATERIAL_LABELS[self.material])
        if self.size_inch is not None:
            parts.append(f"size {_num_text(self.size_inch)} inch")
        if self.colors:
            parts.append("màu " + " hoặc ".join(attr.COLOR_LABELS.get(c, c) for c in self.colors))
        for feature in self.features:
            parts.append("có " + attr.FEATURE_LABELS.get(feature, feature))
        if self.price_min is not None and self.price_max is not None:
            parts.append(f"giá từ {attr.format_price(self.price_min)} đến {attr.format_price(self.price_max)}")
        elif self.price_max is not None:
            parts.append(f"giá dưới {attr.format_price(self.price_max)}")
        elif self.price_min is not None:
            parts.append(f"giá từ {attr.format_price(self.price_min)} trở lên")
        return ", ".join(parts)


def _num_text(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


# -- category / material / features ------------------------------------------------------------------
_ACCESSORY = re.compile(
    r"\bphu kien\b|\bthay (?:the )?(?:banh xe|tay keo|khoa so|num de)\b|\bnum de\b"
    r"|\b(?:banh xe|tay keo|khoa so) (?:vali )?(?:de )?thay\b"
)


def _category(lower: str, t: str) -> Optional[str]:
    if _ACCESSORY.search(t):  # "phụ kiện vali", "thay bánh xe vali": spare parts, not a suitcase
        return "phukien"
    found = set()
    if re.search(r"\bva ?l[iy]\b|\bvali\w*", t):
        found.add("vali")
    if re.search(r"\bba ?lo\b|\bbalo\w*", t):
        found.add("balo")
    # folded "tui" is also "tui" = "tôi" (I): trust it only with diacritics or a bag word after it
    if re.search(r"\btúi\b", lower) or re.search(
        r"\btui (?:xach|du lich|keo|trong|deo|cong so|dung|nu|da|cheo|tote|hop|vi)\b", t
    ):
        found.add("tui")
    return found.pop() if len(found) == 1 else None  # "túi gắn lên vali" names two: no hard filter


def _material(lower: str, t: str) -> Optional[str]:
    found = set()
    if re.search(r"\bnhua\b|polycarbonate", t):
        found.add("nhua")
    for plastic in attr.PLASTICS:
        if re.search(rf"\b{plastic}\b", t):
            found.add(plastic)
    # folded "vai" is also "vài" (a few): "đi vài ngày"
    if re.search(r"\bvải\b", lower) or re.search(
        r"\bva ?l[iy] vai\b|\bvai (?:du|polyester|nylon|canvas|oxford)\b|\b(?:chat lieu|bang) vai\b", t
    ):
        found.add("vai")
    if re.search(r"\b(?:túi|ví|balo|ba lô|vali) da\b|\bda (?:thật|bò|pu)\b", lower):
        found.add("da")
    # folded "nhom" is also "nhóm" (group): trust it with diacritics or as "khung nhom" / "nhom nguyen khoi"
    if re.search(r"\bnhôm\b", lower) or re.search(r"\bkhung nhom\b|\bnhom nguyen khoi\b", t):
        return "nhom"
    specific = found & set(attr.PLASTICS)
    groups = found - set(attr.PLASTICS)
    if specific:
        groups.add("nhua")
    if len(groups) != 1:
        return None
    group = groups.pop()
    if group == "nhua" and len(specific) == 1:
        return specific.pop()
    return group


def _features(t: str) -> list[str]:
    return [key for key, pattern in attr.FEATURE_PATTERNS.items() if re.search(pattern, t)]


# -- colours --------------------------------------------------------------------------------------------
_COLOR_BASES = {"hong", "den", "do", "trang", "xam", "xanh", "vang", "nau", "tim", "be", "kem", "cam", "bac", "ghi"}
# safe without "màu" only when written with diacritics (folded forms collide: đến, đó, vâng, tìm ...)
_FREE_STANDING = {"hồng", "đen", "đỏ", "trắng", "xám", "xanh", "vàng", "nâu", "tím"}
_MODIFIERS = {
    "xanh": {"navy": "xanh navy", "than": "xanh than", "duong": "xanh duong", "bien": "xanh duong",
             "la": "xanh la", "reu": "xanh reu", "mint": "xanh mint", "ngoc": "xanh ngoc"},
    "hong": {"pastel": "hong pastel", "dao": "hong dao"},
    "do": {"do": "do do", "ruou": "do ruou", "man": "do ruou"},
    "xam": {"bac": "xam bac", "ghi": "xam"},
    "trang": {"kem": "trang kem"},
    "vang": {"chanh": "vang chanh"},
    "ghi": {},
}
# distinctive enough to trust even without diacritics ("do do" is also "do đó" = therefore: not here)
_SAFE_PAIRS = {"xanh", "hong pastel", "hong dao", "xam bac", "trang kem", "vang chanh", "do ruou"}


def _colors(lower: str) -> list[str]:
    tokens = re.findall(r"\w+", lower)
    folded = [fold(tok) for tok in tokens]
    out: list[str] = []
    i = 0
    while i < len(tokens):
        base = folded[i]
        after_mau = i > 0 and folded[i - 1] == "mau" and tokens[i - 1] != "mẫu"
        if base == "navy":
            out.append("xanh navy")
        elif base in _COLOR_BASES:
            mods = _MODIFIERS.get(base, {})
            nxt = folded[i + 1] if i + 1 < len(tokens) else ""
            if nxt == "nuoc" and i + 2 < len(tokens) and folded[i + 2] == "bien" and base == "xanh":
                key, used = "xanh duong", 3
            elif nxt in mods:
                key, used = mods[nxt], 2
            else:
                key, used = ("xam" if base == "ghi" else base), 1
            accented = tokens[i] in _FREE_STANDING
            safe_pair = used > 1 and (key in _SAFE_PAIRS or base == "xanh")
            unaccented_do = base == "do" and used == 1 and tokens[i] == "do"  # "mau do" is often "mẫu đó"
            if (accented or safe_pair or base == "xanh" or after_mau) and not unaccented_do:
                if key == "do do" and tokens[i] != "đỏ":
                    key = None
                if key:
                    out.append(key)
                    i += used
                    continue
        i += 1
    return list(dict.fromkeys(out))


# -- size -------------------------------------------------------------------------------------------------
_SIZE_WORD_RE = re.compile(r"\b(?:size|sz|kich co|kich thuoc)\s*(\d{2})(?![\d.,])")
_VALI_NUM_RE = re.compile(
    r"\bva ?l[iy]\s+(?:nhua\s+|vai\s+|keo\s+)?(\d{2})(?![\d.,]|\s*(?:k|tr|trieu|nghin|ngan|lit|l|kg|cm|cai|chiec|ngay)\b)"
)
_LAPTOP_BEFORE = re.compile(r"(?:laptop|may tinh|macbook|ipad|tablet)\W*(?:\w+\W+){0,2}$")


def _size(lower: str, t: str) -> Optional[float]:
    sizes = []
    for m in attr.SIZE_RE.finditer(t):
        if _LAPTOP_BEFORE.search(t[max(0, m.start() - 30) : m.start()]):
            continue  # "balo laptop 15.6 inch": the laptop size, not the item size
        sizes.append(float(m.group(1).replace(",", ".")))
    sizes += [float(m.group(1)) for m in _SIZE_WORD_RE.finditer(t)]
    sizes += [float(m.group(1)) for m in re.finditer(r"\bcỡ\s*(\d{2})(?![\d.,])", lower)]
    sizes += [float(m.group(1)) for m in _VALI_NUM_RE.finditer(t)]
    valid = {s for s in sizes if 14 <= s <= 32}
    return valid.pop() if len(valid) == 1 else None


def _size_cmp(t: str) -> Optional[str]:
    if re.search(r"\b(?:lon|to|bu|rong) hon\b", t):
        return "larger"
    if re.search(r"\b(?:nho|be|gon) hon\b", t):
        return "smaller"
    return None


# -- price ------------------------------------------------------------------------------------------------
_NUM = r"(\d+(?:[.,]\d+)?)"
_MILLION_RE = re.compile(
    _NUM + r"\s*(?:trieu|tr|cu)(?![a-z])"
    r"(?:\s*(ruoi|\d{1,3})(?![\d.,]|\s*(?:k|nghin|ngan|inch|in|lit|kg|cm|ngay|cai|chiec)\b))?"
)
_THOUSAND_RE = re.compile(_NUM + r"\s*(?:k|nghin|ngan)(?![a-z])")
_VND_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+|\d{5,})(?![\d.,])\s*(?:d|vnd|dong)?(?![a-z])")
_SHARED_UNIT_RANGE_RE = re.compile(_NUM + r"\s*(?:-|den|toi|~)\s*" + _NUM + r"\s*(trieu|tr|cu|k|nghin|ngan)(?![a-z])")
_RANGE_GAP_RE = re.compile(r"^\s*(?:-|den|toi|~)\s*$")
_MAX_BEFORE = re.compile(
    r"(?:\b(?:duoi|khong qua|khong vuot qua|toi da|max|re hon|thap hon|it hon|ngan sach|budget|chi co)\b|<=?)"
    r"\s*(?:\w+\s+){0,2}$"
)
_MIN_BEFORE = re.compile(
    r"(?:\b(?:tren|it nhat|toi thieu|dat hon|cao hon|nhieu hon|hon)\b|>=?)\s*(?:\w+\s+){0,1}$|\btu\s*$"
)
_MAX_AFTER = re.compile(r"^\s*(?:do lai|tro xuong|tro lai|thoi|la toi da|max)\b")
_MIN_AFTER = re.compile(r"^\s*tro len\b")


def _to_number(text: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
        return float(re.sub(r"[.,]", "", text))
    return float(text.replace(",", "."))


def _amounts(t: str) -> list[tuple[int, int, int]]:
    """(start, end, VND) for every price mention, without overlaps."""
    found: list[tuple[int, int, int]] = []

    def free(s: int, e: int) -> bool:
        return all(e <= fs or s >= fe for fs, fe, _ in found)

    for m in _MILLION_RE.finditer(t):
        value = _to_number(m.group(1)) * 1_000_000
        rest = m.group(2)
        if rest == "ruoi":
            value += 500_000
        elif rest:
            value += int(rest) * {1: 100_000, 2: 10_000, 3: 1_000}[len(rest)]
        found.append((m.start(), m.end(), int(value)))
    for m in _THOUSAND_RE.finditer(t):
        if free(m.start(), m.end()):
            found.append((m.start(), m.end(), int(_to_number(m.group(1)) * 1000)))
    for m in _VND_RE.finditer(t):
        if free(m.start(), m.end()):
            value = int(_to_number(m.group(1)))
            if value >= 10_000:
                found.append((m.start(), m.end(), value))
    return sorted(found)


def _price(t: str) -> tuple[Optional[int], Optional[int]]:
    m = _SHARED_UNIT_RANGE_RE.search(t)
    if m:  # "1-2 triệu", "500 đến 800k"
        unit = 1_000_000 if m.group(3) in ("trieu", "tr", "cu") else 1000
        low, high = sorted((int(_to_number(m.group(1)) * unit), int(_to_number(m.group(2)) * unit)))
        return low, high
    amounts = _amounts(t)
    for (s1, e1, v1), (s2, e2, v2) in zip(amounts, amounts[1:]):
        if _RANGE_GAP_RE.match(t[e1:s2]):  # "từ 1 triệu đến 2 triệu"
            return min(v1, v2), max(v1, v2)
    price_min = price_max = None
    for start, end, value in amounts:
        before, after = t[max(0, start - 30) : start], t[end : end + 20]
        if _MAX_AFTER.search(after):
            price_max = value
        elif _MIN_AFTER.search(after):
            price_min = value
        elif _MAX_BEFORE.search(before):
            price_max = value
        elif _MIN_BEFORE.search(before):
            price_min = value
        else:  # "tầm 1tr5", "mình có 2 triệu": a budget, a little over is fine
            price_max = max(price_max or 0, int(value * APPROX_TOLERANCE))
    return price_min, price_max


# -- trip length -> suitcase size (soft hint) -----------------------------------------------------------------
TRIP_SHORT, TRIP_WEEK, TRIP_LONG = (18.0, 20.0), (24.0,), (28.0,)
TRIP_LABELS = {TRIP_SHORT: "ngắn ngày (1-3 ngày)", TRIP_WEEK: "khoảng 4-7 ngày", TRIP_LONG: "dài ngày (trên 1 tuần)"}
_NUMBER_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}
_DAYS_RE = re.compile(
    r"\b(\d{1,2}|mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi)(?:\s*(?:-|den|toi|~)\s*(\d{1,2}|hai|ba|bon|nam|sau|bay))?\s*"
    r"(ngay|dem|tuan|thang)\b"
)
_LONG_RE = re.compile(r"\b(?:dai ngay|di lau|du hoc|dinh cu|xuat khau lao dong|di xkld|nua thang|ca thang)\b")
_SHORT_RE = re.compile(r"\b(?:ngan ngay|cuoi tuan|di gan|cong tac ngan)\b")
_NOT_A_TRIP = re.compile(r"\b(?:giao|ship|nhan hang|bao hanh|doi tra|tra hang)\b")


def _trip(t: str) -> tuple[tuple[float, ...], str]:
    """'đi 3 ngày' -> (18, 20); '1 tuần' -> (24,); 'dài ngày', 'du học', > 7 ngày -> (28,). With a Vietnamese label."""
    sizes = _trip_sizes(t)
    return sizes, TRIP_LABELS.get(sizes, "")


def _trip_sizes(t: str) -> tuple[float, ...]:
    if _NOT_A_TRIP.search(t):  # "giao 2-3 ngày", "bảo hành 1 tháng"
        return ()
    if _LONG_RE.search(t):
        return TRIP_LONG
    m = _DAYS_RE.search(t)
    if m:
        def num(x: str) -> int:
            return int(x) if x.isdigit() else _NUMBER_WORDS[x]

        n = num(m.group(2) or m.group(1))
        unit = m.group(3)
        days = n * {"ngay": 1, "dem": 1, "tuan": 7, "thang": 30}[unit]
        if days <= 3:
            return TRIP_SHORT
        if days <= 7:
            return TRIP_WEEK
        return TRIP_LONG
    if _SHORT_RE.search(t):
        return TRIP_SHORT
    return ()


def _sort(t: str) -> Optional[str]:
    if re.search(r"\bnhe nhat\b|\bnao\b.*\bnhe hon\b", t):  # "cái nào nhẹ hơn", not "vải hay nhựa nhẹ hơn"
        return "weight_asc"
    if re.search(r"\b(?:dat|mac|xin|cao cap) nhat\b", t):
        return "price_desc"
    if re.search(r"\bre nhat\b|\bgia (?:re|thap)\b|\bre hon\b|\bbinh dan\b|\bgia mem\b", t):
        return "price_asc"
    return None


# -- public API ---------------------------------------------------------------------------------------------
def parse(text: str) -> QueryConstraints:
    lower = (text or "").lower()
    t = fold(text)
    size = _size(lower, t)
    price_min, price_max = _price(t)
    trip_sizes, trip = _trip(t)
    return QueryConstraints(
        category=_category(lower, t),
        material=_material(lower, t),
        size_inch=size,
        colors=tuple(_colors(lower)),
        features=tuple(_features(t)),
        price_min=price_min,
        price_max=price_max,
        sort=_sort(t),
        size_cmp=None if size is not None else _size_cmp(t),
        trip_sizes=trip_sizes,
        trip=trip,
    )


def merge(current: QueryConstraints, previous: QueryConstraints) -> QueryConstraints:
    """Fill what the follow-up leaves open from the previous question (same topic only)."""
    if current.category and previous.category and current.category != previous.category:
        return current  # new topic
    has_price = current.price_min is not None or current.price_max is not None
    return replace(
        current,
        category=current.category or previous.category,
        material=current.material or previous.material,
        size_inch=current.size_inch if current.size_inch is not None or current.size_cmp else previous.size_inch,
        colors=current.colors or previous.colors,
        features=tuple(dict.fromkeys(previous.features + current.features)),
        price_min=current.price_min if has_price else previous.price_min,
        price_max=current.price_max if has_price else previous.price_max,
        trip_sizes=current.trip_sizes or previous.trip_sizes,
        trip=current.trip or previous.trip,
    )


def parse_conversation(question: str, previous_user_turns: Sequence[str] = (), depth: int = 2) -> QueryConstraints:
    """Constraints of `question`, completed from up to `depth` previous user turns (most recent last)."""
    constraints = parse(question)
    for text in reversed(list(previous_user_turns)[-depth:]):
        earlier = parse(text)
        if constraints.category and earlier.category and constraints.category != earlier.category:
            break
        constraints = merge(constraints, earlier)
    return constraints


def price_amounts(text: str) -> list[int]:
    """Every price written in `text`, in VND ("790k", "1tr2", "1.190.000đ", "2 triệu")."""
    t = fold(text)
    amounts = [v for _, _, v in _amounts(t)]
    m = _SHARED_UNIT_RANGE_RE.search(t)
    if m:  # "1-2 triệu": the first number has no unit of its own
        unit = 1_000_000 if m.group(3) in ("trieu", "tr", "cu") else 1000
        amounts.append(int(_to_number(m.group(1)) * unit))
    return amounts
