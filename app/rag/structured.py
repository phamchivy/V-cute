"""Structured answers (P1-5): the model chooses, the code states the facts.

The answer model returns one JSON object::

    {"message": "...", "products": [{"id": "P1", "size": 24, "reason": "..."}], "ask": "..."}

- `message`: what the model says to the customer (the answer, the advice); product specs are not its job;
- `products`: picks among the candidate labels P1..Pn given in the prompt, an optional size and a one-line reason;
- `ask`: an optional question back.

The product lines (name, size, price when listed, weight, capacity, key features, warranty, colours when asked, link)
are rendered here from the catalog text, so a price, weight or warranty can no longer be mistyped or invented. An
unknown label is dropped; an answer that is not valid JSON is retried once by the orchestrator, then templated.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from app.data.attributes import fold
from app.rag.query_parser import price_amounts
from app.rag.retriever import RetrievedProduct

LABEL = "P{i}"
JSON_REMINDER = ('Chỉ trả về MỘT đối tượng JSON dạng {"message": "...", "products": [{"id": "P1", "size": null, '
                 '"reason": "..."}], "ask": ""}, không viết gì ngoài JSON.')
JSON_RETRY = "Câu trả lời vừa rồi không đúng định dạng. " + JSON_REMINDER


@dataclass
class Pick:
    index: int  # position in the candidate list (0-based)
    size: Optional[float] = None
    reason: str = ""


@dataclass
class Reply:
    message: str = ""
    picks: list[Pick] = field(default_factory=list)
    ask: str = ""
    dropped: list[str] = field(default_factory=list)  # labels the model invented or repeated


# -- parsing ------------------------------------------------------------------------------------------------------
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def _json_object(raw: str) -> Optional[dict]:
    text = _FENCE.sub("", (raw or "").strip())
    start = text.find("{")
    if start == -1:
        return None
    end = text.rfind("}")
    if end <= start:
        return None
    try:
        obj = json.loads(text[start: end + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _label_index(value: Any, n: int) -> Optional[int]:
    """"P2" / "p2" / "2" / 2 -> 1 (0-based), None when it is not one of the n candidates."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        i = value
    else:
        m = re.fullmatch(r"\s*(?:p|sp|sản phẩm|san pham)?\s*(\d{1,2})\s*", str(value or ""), re.I)
        if not m:
            return None
        i = int(m.group(1))
    return i - 1 if 1 <= i <= n else None


def _size(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"\d{2}(?:[.,]\d)?", str(value))
    return float(m.group(0).replace(",", ".")) if m else None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def parse_reply(raw: str, n_candidates: int, max_products: int) -> Optional[Reply]:
    """The model's JSON answer, or None when it is not a JSON object with a message, products or ask."""
    obj = _json_object(raw)
    if obj is None:
        return None
    reply = Reply(message=_text(obj.get("message")), ask=_text(obj.get("ask")))
    items = obj.get("products") or []
    if not isinstance(items, list):
        items = []
    seen: set[int] = set()
    for item in items:
        label = item.get("id") if isinstance(item, dict) else item
        index = _label_index(label, n_candidates)
        if index is None or index in seen or len(reply.picks) >= max_products:
            reply.dropped.append(str(label))
            continue
        seen.add(index)
        data = item if isinstance(item, dict) else {}
        reply.picks.append(Pick(index, _size(data.get("size")), _text(data.get("reason"))))
    if not (reply.message or reply.picks or reply.ask):
        return None
    return reply


# -- the catalog text of one product ---------------------------------------------------------------------------
@dataclass
class SizeInfo:
    label: str
    inch: Optional[float] = None
    price: str = ""
    weight: str = ""
    capacity: str = ""
    colors: str = ""
    link: str = ""
    features: list[str] = field(default_factory=list)
    stock: str = ""  # "còn hàng" / "tạm hết hàng" from the shop's sheet (P1-7)
    note: str = ""


@dataclass
class Card:
    name: str
    sizes: list[SizeInfo]
    features: list[str]
    warranty: str = ""


def _pairs(text: str) -> dict[str, str]:
    out = {}
    for part in text.split("; "):
        key, sep, value = part.partition(": ")
        if sep:
            out[key.strip()] = value.strip()
    return out


def _inch(text: str) -> Optional[float]:
    m = re.search(r"(\d{2}(?:[.,]\d)?)\s*(?:inch|in\b|\")", text or "", re.I)
    return float(m.group(1).replace(",", ".")) if m else None


def card(p: RetrievedProduct) -> Card:
    """Parse the context document of a product (schema.to_document) or product line (group_document)."""
    top: dict[str, str] = {}
    size_lines: list[tuple[str, str]] = []
    in_sizes = False
    for line in p.document.split("\n"):
        if line.startswith("Các size:"):
            in_sizes = True
            continue
        if in_sizes and line.startswith("- "):
            label, _, rest = line[2:].partition(": ")
            size_lines.append((label.strip(), rest))
            continue
        in_sizes = False
        key, sep, value = line.partition(": ")
        if sep and key not in top:
            top[key.strip()] = value.strip()
    features = [f.strip() for f in (top.get("Tính năng chung") or top.get("Tính năng") or "").split("; ") if f.strip()]
    variants = p.metadata.get("variants") or []
    family = variants[0].get("family_name") if variants and variants[0].get("family_name") else p.name
    sizes: list[SizeInfo] = []
    if size_lines:
        for i, (label, rest) in enumerate(size_lines):
            kv = _pairs(rest)
            inch = variants[i].get("size_inch") if len(variants) == len(size_lines) else None
            sizes.append(SizeInfo(label, inch if inch is not None else _inch(label), kv.get("Giá", ""),
                                  kv.get("Trọng lượng", ""), kv.get("Dung tích", ""), kv.get("Màu sắc", ""),
                                  kv.get("Link", ""),
                                  [f.strip() for f in kv.get("Tính năng riêng", "").split(", ") if f.strip()],
                                  kv.get("Tình trạng", ""), kv.get("Ghi chú", "")))
    else:
        label = top.get("Kích thước", "")
        inch = variants[0].get("size_inch") if len(variants) == 1 else None
        sizes.append(SizeInfo(label, inch if inch is not None else _inch(label), top.get("Giá", ""),
                              top.get("Trọng lượng", ""), top.get("Dung tích", ""), top.get("Màu sắc", ""),
                              top.get("Link", ""), stock=re.sub(r"\s*\(.*\)$", "", top.get("Tình trạng", "")),
                              note=top.get("Ghi chú của shop", "")))
    name = re.sub(r"\s*\(có \d+ size\)$", "", top.get("Tên sản phẩm", "") or family)
    return Card(name or p.name, sizes, features, top.get("Bảo hành", ""))


# -- rendering ------------------------------------------------------------------------------------------------------
# Short labels for long feature sentences: (folded pattern, label). Order = default priority.
FEATURE_LABELS: tuple[tuple[str, str], ...] = (
    (r"\btsa\b", "khóa TSA"),
    (r"\bkhung nhom\b", "khung nhôm"),
    (r"\b(?:op|boc|bo)\b.{0,30}\bgoc\b", "ốp góc chống va đập"),  # "Ốp bảo vệ tăng cường ở các góc"
    (r"\b360", "bánh xe xoay 360°"),  # "360°êm ái" folds to "360degem ai"
    (r"\bmo rong\b", "khóa kéo mở rộng"),
    (r"\busb\b", "cổng sạc USB"),
    (r"\bchong tham\b|\bchong nuoc\b", "chống thấm nước"),
    (r"\bchong gu\b", "chống gù"),
    (r"\blaptop\b", "ngăn laptop"),
    (r"\bngan (?:luoi|phu)\b", "ngăn lưới phụ"),
    (r"\bmoc treo\b|\bmoc (?:do|tui)\b", "móc treo đồ"),
)
PRIORITY_FEATURES = {"chong vo": ("ốp góc chống va đập", "khung nhôm"), "ben": ("khung nhôm", "ốp góc chống va đập")}
MAX_FEATURES = 2
MAX_SIZE_LINES = 3  # a line with more sizes shows their range instead
_ASKS_COLOR = re.compile(r"màu|mầu", re.I)


def feature_labels(features: Sequence[str], question: str = "", priorities: Sequence[str] = ()) -> list[str]:
    """Up to MAX_FEATURES short labels: the ones the customer asked about first, then their priorities, then the
    default order."""
    folded = [fold(f) for f in features]
    present = [label for pattern, label in FEATURE_LABELS if any(re.search(pattern, f) for f in folded)]
    q = fold(question)
    asked = [label for pattern, label in FEATURE_LABELS if label in present and re.search(pattern, q)]
    wanted = [label for p in priorities for label in PRIORITY_FEATURES.get(p, ()) if label in present]
    out: list[str] = []
    for label in [*asked, *wanted, *present]:
        if label not in out:
            out.append(label)
    return out[: max(MAX_FEATURES, len(asked))]


def _weight(value: str) -> str:
    return value.replace(" ", "") if value else ""


def _capacity(value: str) -> str:
    v = value.strip()
    if not v:
        return ""
    return f"{v} lít" if re.fullmatch(r"[\d.,\s-]+", v) else v


def _priced(price: str) -> bool:
    return bool(price) and not fold(price).startswith("lien he")


def choose_size(c: Card, wanted: Sequence[Optional[float]]) -> Optional[SizeInfo]:
    """The size line to show: the first wanted size the product has; None = show the range."""
    if len(c.sizes) == 1:
        return c.sizes[0]
    for inch in wanted:
        if inch is None:
            continue
        for s in c.sizes:
            if s.inch is not None and abs(s.inch - inch) < 0.6:
                return s
    return None


def _price_summary(sizes: Sequence[SizeInfo]) -> list[str]:
    """Listed prices of a line: one price, "giá từ <lowest>", or per size when only some sizes are priced."""
    priced = [(s, price_amounts(s.price)) for s in sizes if _priced(s.price)]
    priced = [(s, a[0]) for s, a in priced if a]
    if not priced:
        return []
    if len(priced) < len(sizes):
        return [f"{s.label}: {s.price}" for s, _ in priced[:2]]
    amounts = {a for _, a in priced}
    low = min(priced, key=lambda x: x[1])[0]
    return [low.price] if len(amounts) == 1 else [f"giá từ {low.price}"]


def _range(values: list[str]) -> str:
    nums = []
    for v in values:
        m = re.search(r"\d+(?:[.,]\d+)?", v or "")
        if m:
            nums.append(float(m.group(0).replace(",", ".")))
    if not nums:
        return ""
    lo, hi = min(nums), max(nums)
    fmt = lambda x: (str(int(x)) if x == int(x) else str(x))  # noqa: E731
    return f"{fmt(lo)}kg" if lo == hi else f"{fmt(lo)}–{fmt(hi)}kg"


def product_line(p: RetrievedProduct, *, size: Optional[float] = None, fallback_sizes: Sequence[Optional[float]] = (),
                 question: str = "", priorities: Sequence[str] = (), size_lines: bool = True) -> tuple[str, str]:
    """("• name – facts", link) for one product, from its catalog text only. `size_lines`: list every size of a
    short line on its own row (one product presented); else the size range."""
    c = card(p)
    # the customer's size (message, profile, trip) wins; the model's own choice only narrows a long size range
    chosen = choose_size(c, fallback_sizes) or (choose_size(c, [size]) if len(c.sizes) > MAX_SIZE_LINES else None)
    facts: list[str] = []
    sub: list[str] = []
    if chosen is not None:
        name = c.name if not chosen.label or len(c.sizes) == 1 else f"{c.name} ({chosen.label})"
        if len(c.sizes) == 1 and chosen.label and chosen.label.lower() not in c.name.lower():
            facts.append(chosen.label)
        if _priced(chosen.price):
            facts.append(chosen.price)
        if chosen.weight:
            facts.append(_weight(chosen.weight))
        if chosen.capacity:
            facts.append(_capacity(chosen.capacity))
        extra = chosen.features
        colors, link = chosen.colors, chosen.link
        if chosen.stock:
            facts.append(chosen.stock + (f" ({chosen.note})" if chosen.note else ""))
    elif size_lines and len(c.sizes) <= MAX_SIZE_LINES:
        name = c.name  # every size on its own line: "còn size lớn hơn không?" -> both sizes with their prices
        for sz in c.sizes:
            bits = [b for b in (sz.price if _priced(sz.price) else "", _weight(sz.weight), _capacity(sz.capacity),
                                sz.stock + (f" ({sz.note})" if sz.note else "") if sz.stock else "") if b]
            sub.append(f"  – {sz.label}" + (f": {', '.join(bits)}" if bits else ""))
        extra = []
        colors = ", ".join(dict.fromkeys(c for sz in c.sizes if sz.colors for c in sz.colors.split(", ")))
        link = next((sz.link for sz in c.sizes if sz.link), "")
    else:
        name = c.name
        labels = [s.label for s in c.sizes if s.label]
        inches = [s.inch for s in c.sizes if s.inch is not None]
        if inches and len(inches) == len(c.sizes):
            facts.append("size " + "/".join(str(int(i)) if i == int(i) else str(i) for i in inches) + " inch")
        elif labels:
            facts.append("các size " + ", ".join(labels))
        facts += _price_summary(c.sizes)
        weight = _range([s.weight for s in c.sizes])
        if weight:
            facts.append(weight)
        extra = []
        colors = next((s.colors for s in c.sizes if s.colors), "")
        link = next((s.link for s in c.sizes if s.link), "")
    facts += feature_labels([*c.features, *extra], question, priorities)
    if c.warranty:
        facts.append(f"bảo hành {c.warranty}")
    if colors and _ASKS_COLOR.search(question or ""):
        facts.append(f"màu {colors}")
    line = f"• {name}" + (f": {', '.join(facts)}" if facts else "")
    return "\n".join([line, *sub]), link


# closing questions that do not help choose (P1-8 judge: "câu hỏi cuối chung chung, thừa")
GENERIC_ASK = re.compile(r"\b(?:co )?(?:ung|thich|uu tien|chon|chot)(?: duoc)? (?:mau|cai) nao|\bcan (?:them|xem them|em goi y them)\b|"
                         r"\bmuon (?:xem them|em goi y them|tham khao them)\b|\bcan (?:em )?ho tro (?:gi )?them\b|"
                         r"\bco (?:ung|thich|hai long)(?: voi)? mau (?:nay|do)\b|\bgoi y (?:them )?mau (?:nao )?khac\b")
# what a follow-up question is about: only those facts are repeated for a product already shown
_ASKS = {"weight": r"\b(?:nang|nhe|kg|can nang|trong luong)\b", "price": r"\b(?:gia|bao nhieu tien|nhieu tien)\b",
         "size": r"\b(?:size|inch|kich thuoc|co nao|lon|nho)\b", "capacity": r"\b(?:lit|dung tich|chua|dung duoc)\b",
         "warranty": r"\bbao hanh\b", "colors": r"\bmau\b(?! ?(?:nay|do|khac|nao))|\bmau (?:gi|sac)\b",
         "link": r"\b(?:link|anh|hinh|xem)\b", "features": r"\b(?:tsa|khoa|banh|usb|ngan|chong|mo rong)\b"}


def asked_facts(question: str) -> set[str]:
    q = fold(question)
    found = {kind for kind, pattern in _ASKS.items() if re.search(pattern, q)}
    if re.search(r"màu|mầu", question or "", re.I):
        found.add("colors")
    return found


def _dạ(message: str) -> str:
    """Messages start with "Dạ" (persona); "Shop của em ..." -> "Dạ shop của em ..."."""
    m = message.lstrip()
    if not m or fold(m[:2]) == "da":
        return message
    if len(m) > 1 and m[0].isupper() and m[1].islower():
        m = m[0].lower() + m[1:]
    return "Dạ " + m


def render(reply: Reply, products: Sequence[RetrievedProduct], *, fallback_sizes: Sequence[Optional[float]] = (),
           question: str = "", priorities: Sequence[str] = (), last_bot: str = "",
           polish=lambda s: s, repeated: Sequence[str] = ()) -> tuple[str, list[RetrievedProduct]]:
    """message + one rendered line (and the model's reason) per pick + at most one link + ask.

    `repeated`: ids of products the previous answer already showed; for those only the facts the customer is
    asking about are printed again (P1-8 judge: "lặp lại thẻ sản phẩm"). Returns the text and the products it
    presents."""
    parts = [_dạ(polish(reply.message))] if reply.message else []
    shown: list[RetrievedProduct] = []
    link_out = ""
    asked = asked_facts(question)
    for pick in reply.picks:
        p = products[pick.index]
        shown.append(p)
        again = p.id in repeated
        if again:
            line, link = compact_line(p, asked, size=pick.size, fallback_sizes=fallback_sizes, question=question)
        else:
            line, link = product_line(p, size=pick.size, fallback_sizes=fallback_sizes, question=question,
                                      priorities=priorities, size_lines=len(reply.picks) == 1)
        reason = "" if again else (polish(pick.reason) if pick.reason and not _repeats(pick.reason, reply.message) else "")
        reason = reason[:1].upper() + reason[1:]
        if line:
            parts.append(line + (f"\n  {reason}" if reason else ""))
        if link and not link_out and (link not in (last_bot or "") or "link" in asked):
            if not again or "link" in asked:
                link_out = link
    if link_out and shown:
        parts.append(f"Link: {link_out}")
    ask = reply.ask
    if ask and (_repeats(ask, reply.message) or GENERIC_ASK.search(fold(ask))):
        ask = ""
    if ask:
        parts.append(polish(ask))
    return "\n".join(x for x in parts if x).strip(), shown


def compact_line(p: RetrievedProduct, asked: set[str], *, size: Optional[float] = None,
                 fallback_sizes: Sequence[Optional[float]] = (), question: str = "") -> tuple[str, str]:
    """A product the customer already saw: only the asked facts ("" when the question asks for none)."""
    full, link = product_line(p, size=size, fallback_sizes=fallback_sizes, question=question)
    wanted = asked - {"link"}
    if not wanted:
        return "", link
    return full, link


def _repeats(reason: str, message: str) -> bool:
    """The reason says again what the message already said (live check: the same sentence twice)."""
    words = [w for w in re.findall(r"\w+", fold(reason)) if len(w) > 1]
    if not words:
        return True
    said = set(re.findall(r"\w+", fold(message)))
    return sum(w in said for w in words) / len(words) >= 0.7


def drop_questions(message: str) -> str:
    """The message without its questions (the clarifying question is asked once, by the policy)."""
    sentences = re.findall(r"[^.!?\n]+[.!?]*\s*", message or "")
    kept = "".join(s for s in sentences if not s.rstrip().endswith("?")).strip()
    return kept or ""


def prose(reply: Reply) -> str:
    """What the model wrote itself (for the length check: rendered lines do not count)."""
    return "\n".join(x for x in (reply.message, *(p.reason for p in reply.picks), reply.ask) if x)


def template(products: Sequence[RetrievedProduct], address: str, intro: str, *, max_products: int = 2,
             fallback_sizes: Sequence[Optional[float]] = (), question: str = "") -> str:
    """Safe answer from the catalog only: an intro line and the rendered product lines."""
    lines = [intro]
    for p in products[:max_products]:
        lines.append(product_line(p, fallback_sizes=fallback_sizes, question=question,
                                  size_lines=max_products == 1 or len(products) == 1)[0])
    cap = address[:1].upper() + address[1:]
    if products:
        lines.append(f"{cap} muốn em tư vấn kỹ mẫu nào ạ?")
    return "\n".join(lines)
