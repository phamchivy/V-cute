"""Checks an answer against the products it was written from, before it is sent.

- every price in the answer must be a price of a product in the context, an amount the customer wrote, or the
  difference of two such amounts ("rẻ hơn 200.000đ", "còn dư 210.000đ");
- every size ("N inch") must appear in the context, in the customer's messages or in the general size advice;
- no English words outside product names, brands and a few loanwords shops use ("size", "laptop", "ship" ...).

On a violation the orchestrator asks the model once more with `correction_note()`; if the second answer still
fails, it sends `safe_answer()`: the product list from the context, without free text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Iterable, Optional, Sequence

from app.data import attributes as attr
from app.data.attributes import fold
from app.rag.query_parser import price_amounts
from app.rag.retriever import RetrievedProduct, SearchResult

KNOWLEDGE_SIZES = {18.0, 20.0, 24.0, 28.0}  # the general size advice in config/prompts/system_prompt.txt
LOANWORDS = {
    "size", "inch", "laptop", "ipad", "macbook", "tablet", "shop", "online", "link", "ok", "cabin", "mini", "sale",
    "inbox", "fanpage", "combo", "voucher", "freeship", "ship", "cute", "kg", "cm", "mm", "ml", "x", "vali", "valy",
    "balo", "zalo", "messenger", "facebook", "page", "k", "tr", "vnd",  # 790k, 1tr2, VND
}
_SYLLABLE = re.compile(r"(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?[aeiouy]{1,3}(?:ch|ng|nh|[cmnpt])?")
_URL = re.compile(r"https?://\S+")


@dataclass
class GuardReport:
    bad_prices: list[int] = field(default_factory=list)
    bad_sizes: list[float] = field(default_factory=list)
    english: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.bad_prices or self.bad_sizes or self.english)

    @property
    def kinds(self) -> list[str]:
        return [k for k, v in (("price", self.bad_prices), ("size", self.bad_sizes), ("english", self.english)) if v]

    def problems(self) -> list[str]:
        out = [f"giá {attr.format_price(p)} không có trong danh sách sản phẩm" for p in self.bad_prices]
        out += [f"size {_num(s)} inch không có trong danh sách" for s in self.bad_sizes]
        if self.english:
            out.append("có từ tiếng Anh: " + ", ".join(self.english))
        return out


def _num(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


def _sizes(text: str) -> set[float]:
    return {float(m.group(1).replace(",", ".")) for m in attr.SIZE_RE.finditer(fold(text))}


def english_words(text: str, vocabulary: Iterable[str] = ()) -> list[str]:
    """ASCII words that are not a Vietnamese syllable, a known loanword, an acronym or a word of the context."""
    known = set(LOANWORDS) | {w.lower() for w in vocabulary}
    out = []
    for word in re.findall(r"[^\W\d_]+", _URL.sub(" ", text or "")):
        if not word.isascii():
            continue
        low = word.lower()
        if low in known or (word.isupper() and len(word) <= 5) or _SYLLABLE.fullmatch(low):
            continue
        if low not in out:
            out.append(low)
    return out


class AnswerGuard:
    def check(self, answer: str, products: Sequence[RetrievedProduct], customer_texts: Sequence[str] = ()) -> GuardReport:
        context = "\n".join(p.document for p in products)
        customer = "\n".join(customer_texts)

        allowed = set(price_amounts(context)) | set(price_amounts(customer))
        allowed |= {abs(a - b) for a, b in combinations(allowed, 2)}
        bad_prices = sorted({p for p in price_amounts(answer) if p not in allowed})

        allowed_sizes = _sizes(context) | _sizes(customer) | KNOWLEDGE_SIZES
        bad_sizes = sorted(s for s in _sizes(answer) if s not in allowed_sizes)

        vocabulary = re.findall(r"[^\W\d_]+", fold(context + "\n" + customer))
        return GuardReport(bad_prices, bad_sizes, english_words(answer, vocabulary))


def correction_note(report: GuardReport) -> str:
    return (
        "Câu trả lời vừa rồi có lỗi: " + "; ".join(report.problems()) + ". "
        "Hãy viết lại câu trả lời cho khách: chỉ dùng đúng giá và size có trong danh sách sản phẩm, "
        "không dùng từ tiếng Anh, giữ đúng các quy tắc xưng hô và trình bày."
    )


def _variants(p: RetrievedProduct) -> list[dict]:
    return p.metadata.get("variants") or [{"name": p.metadata.get("name", p.name), "price": p.metadata.get("price")}]


def safe_answer(products: Sequence[RetrievedProduct], address: str, search: Optional[SearchResult] = None,
                max_products: int = 3, max_lines: int = 6) -> str:
    """Templated answer from the context only (used when the model's answer fails the guard twice)."""
    cap = address[:1].upper() + address[1:]
    if not products:
        return f'Dạ em chưa tìm thấy mẫu phù hợp ạ. {cap} nhắn "gặp nhân viên" để nhân viên kiểm tra kho giúp mình nha.'
    if search and search.relaxed and search.constraints:
        intro = f"Dạ shop chưa có mẫu đúng yêu cầu ({search.constraints.describe()}) ạ, các mẫu gần nhất là:"
    else:
        intro = f"Dạ em gửi {address} các mẫu phù hợp ạ:"
    lines = [f"• {v['name']} – {attr.format_price(v.get('price'))}" for p in products[:max_products] for v in _variants(p)]
    return "\n".join([intro, *lines[:max_lines], f"{cap} muốn em tư vấn kỹ mẫu nào ạ?"])
