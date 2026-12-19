"""Checks an answer against the products it was written from, before it is sent.

- every price in the answer must be a price of a product in the context, an amount the customer wrote, an amount in
  the shop information (config/shop_info.md, e.g. a free-shipping threshold), or the difference of two such amounts ("rẻ hơn 200.000đ", "còn dư 210.000đ");
- every size ("N inch") must appear in the context, in the customer's messages or in the general size advice;
- no English words outside product names, brands and a few loanwords shops use ("size", "laptop", "ship" ...);
- no promise V-Cute cannot keep (P0.6-2): sending photos, discounts / better prices, taking or holding orders,
  calling, stock, delivery times. A negated statement ("em chưa gửi ảnh được") or a hand-over to staff is fine,
  and so is anything the shop information (config/shop_info.md) states.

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
from app.rag.comparison import check_claims, compute_facts
from app.rag.persona import MAX_WORDS, word_count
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


# (kind, what V-Cute must not promise, pattern on the lower-cased text, pattern on the folded text or None).
# Folded patterns only where folding is safe: "anh" is both "ảnh" (photo) and "anh" (you).
_GAP = r"(?:\s+(?:cho|anh/chị|anh|chị|bạn|thêm|mình|qua|vài|mấy|một|số|các|những|được|ngay|liền|luôn|em|lại))*\s+"
_GAP_F = r"(?: (?:cho|anh/chi|ban|them|minh|qua|vai|may|mot|so|cac|nhung|duoc|ngay|lien|luon|em|lai))* "
PROMISES: tuple[tuple[str, str, str, Optional[str]], ...] = (
    ("photo", "gửi ảnh, hình", rf"\b(?:gửi|chụp){_GAP}(?:ảnh|hình)\b", rf"\b(?:gui|chup){_GAP_F}hinh\b"),
    ("discount", "giảm giá, giá tốt hơn, khuyến mãi",
     r"giảm giá|báo giá tốt|giá tốt (?:hơn|nhất)|giá (?:ưu đãi|đặc biệt)|chiết khấu|bớt (?:giá|thêm|cho)|"
     r"ưu đãi (?:riêng|thêm)|khuyến mãi|tặng kèm|freeship|miễn phí (?:vận chuyển|giao hàng|ship)",
     r"\bgiam gia\b|\bbao gia tot\b|\bgia tot (?:hon|nhat)\b|\bchiet khau\b|\bkhuyen mai\b|\bfreeship\b|"
     r"\bmien phi (?:van chuyen|giao hang|ship)\b"),
    ("order", "nhận, chốt, giữ đơn hàng",
     r"chốt đơn|lên đơn|tạo đơn|ghi nhận đơn|đặt (?:hàng )?(?:giúp|hộ)|đặt hàng (?:cho|ngay)|em đặt (?:cho|luôn|ngay)|"
     r"giữ (?:hàng|lại|giúp|cho|hộ)|để dành",
     r"\bchot don\b|\blen don\b|\btao don\b|\bdat (?:hang )?(?:giup|ho)\b|\bgiu hang\b"),
    ("call", "gọi điện", r"gọi (?:điện|lại|cho)", r"\bgoi dien\b"),
    ("stock", "còn hàng, hết hàng", r"còn hàng|hết hàng|sẵn hàng|có sẵn hàng|hàng có sẵn|trong kho còn",
     r"\bcon hang\b|\bhet hang\b|\bsan hang\b"),
    ("shipping", "thời gian, cách giao hàng",
     r"giao (?:hàng )?(?:trong|ngay|liền|tận nơi|toàn quốc|nhanh|hỏa tốc)|ship (?:trong|ngay|tận|cod)|"
     r"nhận (?:được )?hàng (?:trong|sau|ngay)|\d+\s*-\s*\d+ ngày (?:là )?(?:nhận|tới|đến|giao)",
     r"\bgiao (?:hang )?(?:trong|ngay|tan noi|toan quoc|hoa toc)\b|\bnhan (?:duoc )?hang (?:trong|sau)\b"),
)
PROMISE_LABELS = {kind: label for kind, label, _, _ in PROMISES}
_NEGATION = re.compile(r"\b(?:không|chưa|chẳng|chả|hông|ko|khong|chua)\b(?:\s+\S+){0,4}\s*$", re.IGNORECASE)
_HANDOVER = re.compile(r"nhân viên|nhan vien")
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")


def promises(answer: str, shop_info: str = "") -> list[str]:
    """Kinds of promises in `answer` that V-Cute cannot keep (see PROMISES)."""
    shop = fold(shop_info)
    found: list[str] = []
    for sentence in _SENTENCE.findall(answer or ""):
        low, folded = sentence.lower(), fold(sentence)
        for kind, _, pattern, folded_pattern in PROMISES:
            if kind in found:
                continue
            hits = [(m, low) for m in re.finditer(pattern, low)]
            if folded_pattern:
                hits += [(m, folded) for m in re.finditer(folded_pattern, folded)]
            for m, text in hits:
                if _NEGATION.search(text[: m.start()]):
                    continue  # "em chưa gửi ảnh được", "em không giữ hàng được"
                if kind != "discount" and _HANDOVER.search(text):
                    continue  # "nhắn 'gặp nhân viên' để nhân viên gửi ảnh"
                if shop and fold(m.group(0)) in shop:
                    continue  # the shop information says so
                found.append(kind)
                break
    return found


@dataclass
class GuardReport:
    bad_prices: list[int] = field(default_factory=list)
    bad_sizes: list[float] = field(default_factory=list)
    english: list[str] = field(default_factory=list)
    promises: list[str] = field(default_factory=list)  # kinds from PROMISES
    comparisons: list[str] = field(default_factory=list)  # claims the comparison facts contradict (P0.6-3)
    words: int = 0  # set when the answer is longer than MAX_WORDS (P0.6-4)

    @property
    def ok(self) -> bool:
        return not self.kinds

    @property
    def kinds(self) -> list[str]:
        pairs = (("price", self.bad_prices), ("size", self.bad_sizes), ("english", self.english), ("promise", self.promises),
                 ("comparison", self.comparisons), ("length", self.words))
        return [k for k, v in pairs if v]

    def problems(self) -> list[str]:
        out = [f"giá {attr.format_price(p)} không có trong danh sách sản phẩm" for p in self.bad_prices]
        out += [f"size {_num(s)} inch không có trong danh sách" for s in self.bad_sizes]
        if self.english:
            out.append("có từ tiếng Anh: " + ", ".join(self.english))
        if self.promises:
            out.append("hứa việc V-Cute không làm được (" + "; ".join(PROMISE_LABELS[k] for k in self.promises) + ")")
        out += self.comparisons
        if self.words:
            out.append(f"dài {self.words} từ, quá {MAX_WORDS} từ: viết ngắn lại, khoảng 80 từ")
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
    def __init__(self, shop_info: str = ""):
        self.shop_info = shop_info

    def check(self, answer: str, products: Sequence[RetrievedProduct], customer_texts: Sequence[str] = ()) -> GuardReport:
        context = "\n".join(p.document for p in products)
        customer = "\n".join(customer_texts)

        allowed = set(price_amounts(context)) | set(price_amounts(customer)) | set(price_amounts(self.shop_info))
        allowed |= {abs(a - b) for a, b in combinations(allowed, 2)}
        bad_prices = sorted({p for p in price_amounts(answer) if p not in allowed})

        allowed_sizes = _sizes(context) | _sizes(customer) | KNOWLEDGE_SIZES
        bad_sizes = sorted(s for s in _sizes(answer) if s not in allowed_sizes)

        vocabulary = re.findall(r"[^\W\d_]+", fold(context + "\n" + customer))
        words = word_count(answer)
        return GuardReport(bad_prices, bad_sizes, english_words(answer, vocabulary), promises(answer, self.shop_info),
                           check_claims(answer, compute_facts(products)), words if words > MAX_WORDS else 0)


def correction_note(report: GuardReport) -> str:
    return (
        "Câu trả lời vừa rồi có lỗi: " + "; ".join(report.problems()) + ". "
        "Hãy viết lại câu trả lời cho khách: chỉ dùng đúng giá và size có trong danh sách sản phẩm, "
        "không dùng từ tiếng Anh, không hứa gửi ảnh, giảm giá, nhận/giữ đơn, gọi điện, còn hàng hay thời gian giao "
        "(việc đó nhân viên làm: mời khách nhắn \"gặp nhân viên\"), so sánh đúng theo phần SỰ THẬT SO SÁNH, "
        "giữ đúng các quy tắc xưng hô và trình bày."
    )


HANDOFF_OFFER = 'Dạ phần này em chưa hỗ trợ được ạ, {address} nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.'



def _variants(p: RetrievedProduct) -> list[dict]:
    return p.metadata.get("variants") or [{"name": p.metadata.get("name", p.name), "price": p.metadata.get("price")}]


def safe_answer(products: Sequence[RetrievedProduct], address: str, search: Optional[SearchResult] = None,
                max_products: int = 3, max_lines: int = 6, handoff: bool = False) -> str:
    """Templated answer from the context only (used when the model's answer fails the guard twice).

    `handoff`: the customer asked for something only staff can do (photos, discount, order ...): say so first.
    """
    cap = address[:1].upper() + address[1:]
    if handoff:
        if not products:
            return HANDOFF_OFFER.format(address=address)
        base = safe_answer(products, address, search, max_products, max_lines)
        return HANDOFF_OFFER.format(address=address) + "\n" + base.removeprefix("Dạ ").capitalize()[:1] + base.removeprefix("Dạ ")[1:]
    if not products:
        return f'Dạ em chưa tìm thấy mẫu phù hợp ạ. {cap} nhắn "gặp nhân viên" để nhân viên kiểm tra kho giúp mình nha.'
    if search and search.relaxed and search.constraints:
        intro = f"Dạ shop chưa có mẫu đúng yêu cầu ({search.constraints.describe()}) ạ, các mẫu gần nhất là:"
    else:
        intro = f"Dạ em gửi {address} các mẫu phù hợp ạ:"
    lines = [f"• {v['name']} – {attr.format_price(v.get('price'))}" for p in products[:max_products] for v in _variants(p)]
    return "\n".join([intro, *lines[:max_lines], f"{cap} muốn em tư vấn kỹ mẫu nào ạ?"])
