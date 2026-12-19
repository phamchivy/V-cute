"""Comparison facts computed in code from the candidate products (P0.6-3), and a check of the answer's claims.

The model is bad at arithmetic over a product list: P0.5 answers said "vali vải thường nhẹ hơn vali nhựa cùng size"
while the list had a lighter plastic suitcase in the same size. So the facts (lightest / heaviest / cheapest / most
expensive per size and overall, differences, fabric vs plastic weight ranges per size) are computed here, put in the
prompt as "SỰ THẬT SO SÁNH", and the guard checks "nhẹ nhất", "rẻ hơn", "vải thường nhẹ hơn nhựa" ... against them.

Facts are about the products in the list only (the search note says whether that list is the whole catalog).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

from app.data import attributes as attr
from app.data.attributes import fold
from app.rag.retriever import RetrievedProduct

MATERIAL_WORDS = {"vai": "vải", "nhua": "nhựa"}


@dataclass(frozen=True)
class Variant:
    name: str
    family: str
    family_name: str
    size: Optional[float]
    weight: Optional[float]
    price: Optional[int]
    material: str  # vai | nhua | ""


def variants_of(products: Sequence[RetrievedProduct]) -> list[Variant]:
    out = []
    for p in products:
        for v in p.metadata.get("variants") or []:
            out.append(Variant(
                name=v.get("name", p.name), family=p.metadata.get("family", p.id),
                family_name=v.get("family_name") or p.name, size=v.get("size_inch"), weight=v.get("weight_kg"),
                price=v.get("price"), material=v.get("material", ""),
            ))
    return out


def _kg(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"


def _size_label(size: Optional[float]) -> str:
    if size is None:
        return "không có size"
    return f"size {int(size) if size == int(size) else size} inch"


@dataclass
class Extremes:
    lightest: list[Variant] = field(default_factory=list)
    heaviest: list[Variant] = field(default_factory=list)
    cheapest: list[Variant] = field(default_factory=list)
    priciest: list[Variant] = field(default_factory=list)


def _extremes(vs: list[Variant]) -> Extremes:
    out = Extremes()
    weighed = [v for v in vs if v.weight is not None]
    if len({v.family for v in weighed}) >= 2:
        lo, hi = min(v.weight for v in weighed), max(v.weight for v in weighed)
        out.lightest = [v for v in weighed if v.weight == lo]
        out.heaviest = [v for v in weighed if v.weight == hi]
    priced = [v for v in vs if v.price is not None]
    if len({v.family for v in priced}) >= 2:
        lo, hi = min(v.price for v in priced), max(v.price for v in priced)
        out.cheapest = [v for v in priced if v.price == lo]
        out.priciest = [v for v in priced if v.price == hi]
    return out


@dataclass
class ComparisonFacts:
    variants: list[Variant]
    by_size: dict[Optional[float], Extremes]
    overall: Extremes
    # size -> {"vai": (min, max), "nhua": (min, max)} when both materials have weights in that size
    material_ranges: dict[float, dict[str, tuple[float, float]]]
    lines: list[str]

    def block(self) -> str:
        if not self.lines:
            return ""
        return ("SỰ THẬT SO SÁNH (tính sẵn từ danh sách sản phẩm ở trên; mọi câu so sánh, mọi từ \"nhất\", \"hơn\" "
                "phải đúng theo đây):\n" + "\n".join(f"- {line}" for line in self.lines))


def compute_facts(products: Sequence[RetrievedProduct]) -> ComparisonFacts:
    vs = variants_of(products)
    sizes = sorted({v.size for v in vs if v.size is not None})
    by_size = {s: _extremes([v for v in vs if v.size == s]) for s in sizes}
    overall = _extremes(vs)
    lines: list[str] = []

    def describe(label: str, e: Extremes) -> Optional[str]:
        parts = []
        if e.lightest:
            lo, hi = e.lightest[0].weight, e.heaviest[0].weight
            parts.append(f"nhẹ nhất {_names(e.lightest)} ({_kg(lo)}), nặng nhất {_names(e.heaviest)} ({_kg(hi)}), "
                         f"chênh {_kg(hi - lo)}")
        if e.cheapest:
            lo, hi = e.cheapest[0].price, e.priciest[0].price
            parts.append(f"rẻ nhất {_names(e.cheapest)} ({attr.format_price(lo)}), đắt nhất {_names(e.priciest)} "
                         f"({attr.format_price(hi)}), chênh {attr.format_price(hi - lo)}")
        return f"{label}: " + "; ".join(parts) if parts else None

    if len(sizes) > 1 or any(v.size is None for v in vs):
        for s in sizes:
            line = describe(_size_label(s).capitalize(), by_size[s])
            if line:
                lines.append(line)
    line = describe("Cả danh sách" if len(sizes) > 1 else "Trong danh sách", overall)
    if line:
        lines.append(line)

    material_ranges: dict[float, dict[str, tuple[float, float]]] = {}
    for s in sizes:
        ranges = {}
        for m in MATERIAL_WORDS:
            ws = [v.weight for v in vs if v.size == s and v.material == m and v.weight is not None]
            if ws:
                ranges[m] = (min(ws), max(ws))
        if len(ranges) == 2:
            material_ranges[s] = ranges
            vai, nhua = ranges["vai"], ranges["nhua"]
            if vai[1] < nhua[0]:
                verdict = "ở size này vali vải nhẹ hơn vali nhựa"
            elif nhua[1] < vai[0]:
                verdict = "ở size này vali nhựa nhẹ hơn vali vải"
            else:
                verdict = "hai loại xen kẽ nhau, KHÔNG được nói chung loại nào nhẹ hơn"
            lines.append(f"{_size_label(s).capitalize()}: vali vải {_range(vai)}, vali nhựa {_range(nhua)}: {verdict}")
    return ComparisonFacts(vs, by_size, overall, material_ranges, lines)


def _range(r: tuple[float, float]) -> str:
    return _kg(r[0]) if r[0] == r[1] else f"{_kg(r[0])[:-3]}-{_kg(r[1])}"


def _names(vs: list[Variant]) -> str:
    return " và ".join(dict.fromkeys(v.name for v in vs))


# -- checking the answer --------------------------------------------------------------------------------------
_SUPERLATIVES = {"nhe nhat": "lightest", "nang nhat": "heaviest", "re nhat": "cheapest", "dat nhat": "priciest",
                 "mac nhat": "priciest"}
_SUPERLATIVE_LABELS = {"nhe nhat": "nhẹ nhất", "nang nhat": "nặng nhất", "re nhat": "rẻ nhất", "dat nhat": "đắt nhất",
                       "mac nhat": "đắt nhất"}
_COMPARATIVES = {"nhe hon": ("weight", -1), "nang hon": ("weight", 1), "re hon": ("price", -1), "dat hon": ("price", 1),
                 "mac hon": ("price", 1)}
_NEGATED = re.compile(r"\b(?:khong|chua|chang)\b(?:\s+\S+){0,3}\s*$")
_SENTENCE = re.compile(r"[^.!?\n]+")
_GENERIC = re.compile(r"\b(vai|nhua)\b(?:(?!\b(?:vai|nhua)\b).){0,40}?\b(nhe|nang) hon\b(?:(?!\b(?:vai|nhua)\b).){0,25}?\b(vai|nhua)\b")


def _codes(family_name: str) -> list[str]:
    """Words of the product line name that identify it: model codes ('6101', 'm602'), else the whole name."""
    words = re.findall(r"[a-z0-9]+", fold(family_name))
    codes = [w for w in words if any(ch.isdigit() for ch in w) and not re.fullmatch(r"\d{2}(?:inch)?", w)]
    return codes or [fold(family_name)]


def _mentions(sentence: str, families: dict[str, str]) -> list[tuple[int, str]]:
    """(position, family) of every product line named in the folded sentence."""
    out = []
    for family, name in families.items():
        for code in _codes(name):
            m = re.search(rf"(?<![a-z0-9]){re.escape(code)}(?![a-z0-9])", sentence)
            if m:
                out.append((m.start(), family))
                break
    return sorted(out)


def check_claims(answer: str, facts: ComparisonFacts) -> list[str]:
    """Comparisons in `answer` that the facts contradict, as Vietnamese problem texts."""
    if not facts.variants:
        return []
    families = {v.family: v.family_name for v in facts.variants}
    problems: list[str] = []
    for raw in _SENTENCE.findall(answer or ""):
        s = fold(raw)
        sizes = {float(m.group(1).replace(",", ".")) for m in attr.SIZE_RE.finditer(s)}
        named = _mentions(s, families)
        for key, which in _SUPERLATIVES.items():
            for m in re.finditer(rf"\b{key}\b", s):
                if _NEGATED.search(s[: m.start()]) or not named:
                    continue
                scopes = [facts.by_size[x] for x in sizes if x in facts.by_size] or [facts.overall, *facts.by_size.values()]
                winners = {v.family for e in scopes for v in getattr(e, which)}
                if winners and not any(f in winners for _, f in named):
                    problems.append(f"câu \"{raw.strip()}\" sai: theo SỰ THẬT SO SÁNH, {_SUPERLATIVE_LABELS[key]} là mẫu khác")
                    break
        for key, (attr_name, sign) in _COMPARATIVES.items():
            for m in re.finditer(rf"\b{key}\b", s):
                if _NEGATED.search(s[: m.start()]):
                    continue
                before = [f for pos, f in named if pos < m.start()]
                after = [f for pos, f in named if pos > m.start()]
                if before and after and before[-1] != after[0]:
                    if _contradicts(facts, before[-1], after[0], attr_name, sign, sizes):
                        problems.append(f"câu \"{raw.strip()}\" sai so với SỰ THẬT SO SÁNH")
        g = _GENERIC.search(s)
        negated = g and (_NEGATED.search(s[: g.start()]) or re.search(r"\b(?:khong|chua|chang)\b", g.group(0)))
        if g and g.group(1) != g.group(3) and not negated:
            lighter = g.group(1) if g.group(2) == "nhe" else g.group(3)
            heavier = g.group(3) if lighter == g.group(1) else g.group(1)
            for size, ranges in facts.material_ranges.items():
                if sizes and size not in sizes:
                    continue
                if not ranges[lighter][1] < ranges[heavier][0]:
                    problems.append(
                        f"câu \"{raw.strip()}\" sai: ở {_size_label(size)} vali {MATERIAL_WORDS[heavier]} có mẫu nhẹ "
                        f"bằng hoặc nhẹ hơn vali {MATERIAL_WORDS[lighter]}")
                    break
    return list(dict.fromkeys(problems))


def _contradicts(facts: ComparisonFacts, a: str, b: str, attr_name: str, sign: int, sizes: set[float]) -> bool:
    """True when "a <comparative> b" is false at every size both have (or at the sizes named in the sentence)."""
    def values(family: str) -> dict[Optional[float], float]:
        out = {}
        for v in facts.variants:
            value = v.weight if attr_name == "weight" else v.price
            if v.family == family and value is not None:
                out[v.size] = value
        return out

    va, vb = values(a), values(b)
    common = [s for s in va if s in vb and (not sizes or s in sizes)]
    if not common:
        if not va or not vb or sizes:
            return False
        pairs = [(min(va.values()), min(vb.values()))]
    else:
        pairs = [(va[s], vb[s]) for s in common]
    # "a nhẹ hơn b" (sign -1) is false when a >= b everywhere; "a nặng hơn b" (sign +1) when a <= b everywhere
    return all(x <= y for x, y in pairs) if sign > 0 else all(x >= y for x, y in pairs)
