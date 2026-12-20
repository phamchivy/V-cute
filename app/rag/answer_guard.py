"""Checks an answer against the products it was written from, before it is sent.

- every price in the answer must be a price of a product in the context, an amount the customer wrote, an amount in
  the shop information (config/shop_info.md, e.g. a free-shipping threshold), or the difference of two such amounts ("rẻ hơn 200.000đ", "còn dư 210.000đ");
- every size ("N inch") must appear in the context, in the customer's messages or in the general size advice;
- no English words outside product names, brands and a few loanwords shops use ("size", "laptop", "ship" ...);
- no promise V-Cute cannot keep (P0.6-2): sending photos, discounts / better prices, taking or holding orders,
  calling, stock, delivery times. A negated statement ("em chưa gửi ảnh được") or a hand-over to staff is fine,
  and so is anything the shop information (config/shop_info.md) states.
- no phone number, street address or e-mail that the shop information does not state (P0.6-6: the model invented
  "Số 123 Đường ABC, Quận XYZ");
- every warranty length ("bảo hành 2 năm", "12 tháng") must be a warranty of a product in the context or in the shop
  information (P0.6-6: the model invented "bảo hành 12 tháng" for a catalog without warranty data).
- statements about delivery times, free shipping, payment, the shop's location, returns and the creator must match the
  shop information (P1-0, app/rag/shop_facts.py);
- no internal product id ("HP_8D7081BC", P1-0);
- colours named in a sentence about colour ("có 3 màu xám, đen và xanh dương") must appear in the context, the
  knowledge or the customer's messages (P1-5 live check: colours invented for a product without colour data).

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
from app.rag.shop_facts import ShopFacts, fold_lines, service_claims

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
    ("call", "gọi điện, gửi địa chỉ hay số điện thoại", rf"gọi (?:điện|lại|cho)|gửi{_GAP}(?:địa chỉ|số điện thoại|sđt|số hotline)",
     r"\bgoi dien\b|\bgui (?:cho )?(?:anh/chi |ban )?(?:dia chi|so dien thoai|sdt)\b"),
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
_WARRANTY = re.compile(r"\bbao hanh\b")
_DURATION = re.compile(r"\b(\d{1,2})\s*(nam|thang)\b")


_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}(?!\d)")
_ADDRESS = re.compile(r"\b(?:so|so nha)\s*\d+[a-z]?(?:/\d+)*\s*,?\s*(?:duong|pho|ngo|ngach|hem|kiet)\b|"
                      r"\b(?:quan|phuong|huyen)\s+\d+\b|\b(?:duong|pho)\s+[a-z]+\s+[a-z]+\s*,\s*(?:quan|phuong)\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def invented_contact(answer: str, shop_info: str = "") -> list[str]:
    """Phone numbers, street addresses and e-mails in `answer` that the shop information does not state."""
    found = []
    shop_digits = re.sub(r"\D", "", shop_info or "")
    shop = fold(shop_info or "")
    for m in _PHONE.finditer(answer or ""):
        digits = re.sub(r"\D", "", m.group(0))
        if digits not in shop_digits:
            found.append(m.group(0).strip())
    for m in _ADDRESS.finditer(fold(answer or "")):
        if m.group(0) not in shop:
            found.append(m.group(0))
    found += [m.group(0) for m in _EMAIL.finditer(answer or "") if m.group(0).lower() not in (shop_info or "").lower()]
    return found


_CODE = re.compile(r"\b(?=[\w-]*\d)[\w-]{3,}\b")


def unpriced_mentions(answer: str, products: Sequence[RetrievedProduct]) -> list[str]:
    """Model codes ("S118", "6101") the answer names without any price of that product, when the data has one."""
    found = []
    amounts = set(price_amounts(answer))
    for p in products:
        prices = set(price_amounts(p.document))
        if not prices or prices & amounts:
            continue
        codes = [c for c in _CODE.findall(p.name) if not c.isdigit() or len(c) >= 3]
        for code in codes:
            if re.search(rf"(?<![\w-]){re.escape(code)}(?![\w])", answer, re.IGNORECASE):
                found.append(code)
                break
    return found


def warranty_months(text: str, anywhere: bool = False) -> set[int]:
    """Warranty lengths in months: durations within 40 characters after "bảo hành" (`anywhere`: every duration)."""
    folded = fold(text or "")
    spans = [folded] if anywhere else [folded[m.end(): m.end() + 40] for m in _WARRANTY.finditer(folded)]
    return {int(n) * (12 if unit == "nam" else 1) for span in spans for n, unit in _DURATION.findall(span)}
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")


_STOCK_DATA = re.compile(r"\btinh trang: (?:con hang|tam het hang)\b")
_SLOGAN = re.compile(r"gia tot (?:hon|nhat)")
_FREE_SHIP_PHRASE = re.compile(r"freeship|mien phi (?:van chuyen|giao hang|ship)")
_HOTLINE = re.compile(r"\bhotline\b")


def promises(answer: str, shop_info: str = "", context: str = "") -> list[str]:
    """Kinds of promises in `answer` that V-Cute cannot keep (see PROMISES).

    With shop information, delivery times and free shipping are checked against it by `service_claims()` instead,
    and pointing the customer to the shop's hotline is not a promise to call."""
    # what the shop information affirms: a line marked "(chưa có)" ("Ảnh: (chưa có) → nhân viên gửi ảnh") does not
    shop = "\n".join(line for line in fold_lines(shop_info) if "(chua co)" not in line)
    facts = ShopFacts.parse(shop_info)
    stock_known = bool(_STOCK_DATA.search(fold(context)))  # the shop's price sheet states stock (P1-7)
    found: list[str] = []
    for sentence in _SENTENCE.findall(answer or ""):
        low, folded = sentence.lower(), fold(sentence)
        for kind, _, pattern, folded_pattern in PROMISES:
            if kind in found:
                continue
            if kind == "shipping" and facts.durations:
                continue
            if kind == "stock" and stock_known:
                continue
            if kind == "call" and _HOTLINE.search(folded) and not invented_contact(sentence, shop_info):
                continue
            hits = [(m, low) for m in re.finditer(pattern, low)]
            if folded_pattern:
                hits += [(m, folded) for m in re.finditer(folded_pattern, folded)]
            for m, text in hits:
                if _NEGATION.search(text[: m.start()]):
                    continue  # "em chưa gửi ảnh được", "em không giữ hàng được"
                if kind != "discount" and _HANDOVER.search(text):
                    continue  # "nhắn 'gặp nhân viên' để nhân viên gửi ảnh"
                if shop and fold(m.group(0)) in shop and not _SLOGAN.fullmatch(fold(m.group(0))):
                    continue  # the shop information says so (not its slogan "giá tốt nhất trong tầm chất lượng")
                if kind == "discount" and facts.free_ship and _FREE_SHIP_PHRASE.fullmatch(fold(m.group(0))):
                    continue  # free shipping: checked against the shop information by service_claims()
                found.append(kind)
                break
    return found


# What a customer asks for that only staff can do (P0.6-6). (kind, pattern on the lower-cased text, folded pattern)
STAFF_REQUESTS: tuple[tuple[str, Optional[str], str], ...] = (
    ("photo", r"\b(?:gửi|xem|chụp)\b.{0,20}\b(?:ảnh|hình)\b", r"\b(?:gui|xem|chup)\b.{0,20}\bhinh\b"),
    ("discount", None, r"\b(?:giam gia|bot (?:gia|cho|duoc|chut)|khuyen mai|chiet khau|gia tot|uu dai|freeship)\b"),
    ("order", None, r"\b(?:dat (?:hang|mua|giup|ho|1|mot)|chot don|len don|mua (?:ngay|luon)|lay (?:1|mot) cai)\b"),
    # "còn hàng" (stock) and "còn hãng" (brand) fold to the same text: folded only with a question word after it
    ("stock", r"còn hàng|hết hàng|có sẵn|sẵn hàng", r"\b(?:het hang|san hang|con hang (?:khong|ko|k|ha|a)\b)"),
    ("shipping", None, r"\b(?:ship|giao hang|van chuyen|phi ship|cod|bao lau (?:thi )?(?:nhan|toi|den)|"
                       r"may ngay (?:thi )?(?:nhan|toi|den|giao))\b"),
    ("contact", None, r"\b(?:dia chi|o dau|cua hang|so dien thoai|sdt|hotline|zalo|goi (?:dien|cho))\b"),
    # a price question is staff-only only when the answer has no price (the real catalog lists none)
    ("price", None, r"\bgia\b(?! dinh)|\bbao nhieu tien\b|\bnhieu tien\b|\bbao tien\b"),
)
STAFF_OFFER = 'Phần này {address} nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.'
PRICE_OFFER = 'Giá thì {address} nhắn "gặp nhân viên" để nhân viên báo giá giúp mình nha.'


def staff_requests(question: str, shop_info: str = "") -> list[str]:
    """Kinds of staff-only things the customer asks for (shipping/contact are answered by the shop info, if any)."""
    low, folded = (question or "").lower(), fold(question or "")
    found = []
    for kind, pattern, folded_pattern in STAFF_REQUESTS:
        if shop_info and kind in ("shipping", "contact"):
            continue
        if (pattern and re.search(pattern, low)) or re.search(folded_pattern, folded):
            found.append(kind)
    return found


def offer_staff(answer: str, question: str, address: str, shop_info: str = "") -> str:
    """Add the hand-over line when the customer asked for a staff-only thing and the answer does not offer it."""
    if not answer or _HANDOVER.search(fold(answer)):
        return answer
    kinds = staff_requests(question, shop_info)
    if "price" in kinds and price_amounts(answer):
        kinds.remove("price")  # answered with a price from the catalog
    if not kinds:
        return answer
    offer = PRICE_OFFER if kinds == ["price"] else STAFF_OFFER
    return answer.rstrip() + "\n" + offer.format(address=address)


_ASKS_LINK = re.compile(r"\b(?:link|lien ket|duong dan|website|web)\b")
_DOC_LINK = re.compile(r"Link: (https?://\S+?)(?=[;,\s]|$)", re.M)


def add_link(answer: str, question: str, products: Sequence[RetrievedProduct]) -> str:
    """The customer asked for a link and the answer has none: add the link of the first product shown (P0.6-6)."""
    if not answer or not products or "http" in answer or not _ASKS_LINK.search(fold(question or "")):
        return answer
    sizes = re.findall(r"\b(\d{2}) ?(?:inch|in)\b", fold(question))
    for p in products:
        lines = [line for line in p.document.split("\n") if _DOC_LINK.search(line)]
        if not lines:
            continue
        sized = [line for line in lines if any(re.search(rf"\b{n} inch\b", line) for n in sizes)]
        url = _DOC_LINK.search((sized or lines)[0]).group(1).rstrip(".")
        return answer.rstrip() + "\nLink: " + url
    return answer


@dataclass
class GuardReport:
    """Problems of one answer. "length" and "noprice" are soft: a second answer with only those is still sent."""

    bad_prices: list[int] = field(default_factory=list)
    bad_sizes: list[float] = field(default_factory=list)
    english: list[str] = field(default_factory=list)
    promises: list[str] = field(default_factory=list)  # kinds from PROMISES
    comparisons: list[str] = field(default_factory=list)  # claims the comparison facts contradict (P0.6-3)
    words: int = 0  # set when the answer is longer than MAX_WORDS (P0.6-4)
    bad_warranty: list[int] = field(default_factory=list)  # warranty lengths (months) not in the data (P0.6-6)
    contact: list[str] = field(default_factory=list)  # phone / address / e-mail not in the shop information (P0.6-6)
    unpriced: list[str] = field(default_factory=list)  # products named without their price (soft, P0.6-6)
    service: list[str] = field(default_factory=list)  # shop statements the shop information does not support (P1-0)
    internal_ids: list[str] = field(default_factory=list)  # "HP_8D7081BC" shown to the customer (P1-0)
    colors: list[str] = field(default_factory=list)  # colour names no source mentions (P1-5)

    @property
    def ok(self) -> bool:
        return not self.kinds

    @property
    def kinds(self) -> list[str]:
        pairs = (("price", self.bad_prices), ("size", self.bad_sizes), ("english", self.english), ("promise", self.promises),
                 ("comparison", self.comparisons), ("length", self.words), ("warranty", self.bad_warranty),
                 ("contact", self.contact), ("noprice", self.unpriced), ("service", self.service),
                 ("internal_id", self.internal_ids), ("color", self.colors))
        return [k for k, v in pairs if v]

    def problems(self) -> list[str]:
        out = [f"giá {attr.format_price(p)} không có trong danh sách sản phẩm" for p in self.bad_prices]
        out += [f"size {_num(s)} inch không có trong danh sách" for s in self.bad_sizes]
        if self.english:
            out.append("có từ tiếng Anh: " + ", ".join(self.english))
        if self.promises:
            out.append("hứa việc V-Cute không làm được (" + "; ".join(PROMISE_LABELS[k] for k in self.promises) + ")")
        out += self.comparisons
        if self.bad_warranty:
            out.append("thời gian bảo hành không có trong dữ liệu (chỉ nêu bảo hành đúng như danh sách sản phẩm; "
                       "không có thì nói chưa có thông tin và mời gặp nhân viên)")
        if self.contact:
            out.append("tự đặt ra địa chỉ hoặc số điện thoại của shop (" + "; ".join(self.contact) + "): em chưa có thông "
                       "tin đó, hãy nói thật và mời khách nhắn \"gặp nhân viên\"")
        if self.service:
            out.append("thông tin về shop sai so với THÔNG TIN CỬA HÀNG (" + "; ".join(self.service) + ")")
        if self.internal_ids:
            out.append("có mã nội bộ " + ", ".join(self.internal_ids) + ": gọi sản phẩm bằng tên, không đưa mã")
        if self.colors:
            out.append("nêu màu không có trong dữ liệu (" + ", ".join(self.colors) + "): chỉ nói màu đúng như dòng "
                       "\"Màu sắc\" của mẫu; không có dòng đó thì nói em chưa có thông tin màu của mẫu này, mời khách "
                       "xem ảnh ở link hoặc nhắn \"gặp nhân viên\"")
        if self.unpriced:
            out.append("thiếu giá của mẫu " + ", ".join(self.unpriced) + ": ghi giá đúng như danh sách sản phẩm")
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


INTERNAL_ID = re.compile(r"\bHP_[A-Z0-9][A-Z0-9_-]*\b")
_CARRY_ON = re.compile(r"\bxach tay\b")
_CARRY_NEG = re.compile(r"\b(?:khong|chua|ko|kho)\b(?: \S+){0,3} xach tay|\bky gui\b")


_HOURS_CONTEXT = re.compile(r"\b(?:truc|lam viec|mo cua|ho tro|phan hoi|online)\b")
_HOUR = re.compile(r"\b(\d{1,2})\s*(?:h|gio)\b(?!\s*(?:sang|chieu|toi)?\s*(?:ngay|nam|thang))")


def hours_claims(answer: str, shop_info: str) -> list[str]:
    """Staff / opening hours the shop information does not state ("trực 24/7", "từ 9h đến 21h")."""
    from app.core.notifier import staff_hours  # local: notifier imports nothing from here

    if not shop_info:
        return []
    start, end = staff_hours(shop_info)
    allowed = {start, end, end % 24, 12 if end == 24 else end}
    for sentence in _SENTENCE.findall(answer or ""):
        f = fold(sentence)
        if not _HOURS_CONTEXT.search(f):
            continue
        if re.search(r"24\s*/\s*(?:7|24)", f) and "24/7" not in fold(shop_info):
            return [f"giờ trực đúng như THÔNG TIN CỬA HÀNG ({start}h – {end}h), không nói 24/7"]
        bad = [int(h) for h in _HOUR.findall(f) if int(h) not in allowed]
        if bad:
            return [f"giờ trực đúng như THÔNG TIN CỬA HÀNG ({start}h – {end}h)"]
    return []


def carry_on_claims(answer: str) -> list[str]:
    """"vali 24 inch ... xách tay lên máy bay": 24 inch and larger are checked-baggage sizes (P1-8 judge)."""
    out = []
    for sentence in _SENTENCE.findall(answer or ""):
        f = fold(sentence)
        m = _CARRY_ON.search(f)
        if not m or _CARRY_NEG.search(f):
            continue
        sizes = [(abs(x.start() - m.start()), float(x.group(1).replace(",", "."))) for x in attr.SIZE_RE.finditer(f)]
        if sizes and min(sizes)[1] >= 23:  # the size named closest to "xách tay"
            out.append("vali 24 inch trở lên là size ký gửi, không nói là xách tay lên máy bay được")
            break
    return out

# colour names, longest first; the ambiguous ones ("cam kết", "be", "kem") only right after "màu"
COLORS = ("xanh dương", "xanh lá", "xanh navy", "xanh than", "xanh rêu", "xanh mint", "xanh ngọc", "xanh lam",
          "xanh da trời", "đen", "trắng", "xám", "đỏ", "hồng", "vàng", "tím", "nâu", "xanh", "navy")
_AMBIGUOUS_COLORS = ("cam", "be", "kem", "ghi", "bạc", "rêu", "mint")
_COLOR_RE = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, COLORS)) + r"|(?<=màu )(?:"
                       + "|".join(_AMBIGUOUS_COLORS) + r"))(?!\w)")


def unsourced_colors(answer: str, sources: str) -> list[str]:
    """Colour names in sentences about colour that no source mentions."""
    known = (sources or "").lower()
    found = []
    for sentence in _SENTENCE.findall(answer or ""):
        low = sentence.lower()
        if "màu" not in low:
            continue
        for m in _COLOR_RE.finditer(low):
            color = m.group(1)
            if not re.search(rf"(?<!\w){re.escape(color)}(?!\w)", known) and color not in found:
                found.append(color)
    return found


class AnswerGuard:
    def __init__(self, shop_info: str = ""):
        self.shop_info = shop_info
        self.shop_facts = ShopFacts.parse(shop_info)

    def check(self, answer: str, products: Sequence[RetrievedProduct], customer_texts: Sequence[str] = (),
              knowledge: str = "") -> GuardReport:
        """`knowledge`: the general-knowledge text given to the model this turn (P1-4): its sizes and words count as
        sourced, like the products and the shop information."""
        context = "\n".join(p.document for p in products) + ("\n" + knowledge if knowledge else "")
        customer = "\n".join(customer_texts)

        allowed = set(price_amounts(context)) | set(price_amounts(customer)) | set(price_amounts(self.shop_info))
        allowed |= {abs(a - b) for a, b in combinations(allowed, 2)}
        bad_prices = sorted({p for p in price_amounts(answer) if p not in allowed})

        allowed_sizes = _sizes(context) | _sizes(customer) | KNOWLEDGE_SIZES
        bad_sizes = sorted(s for s in _sizes(answer) if s not in allowed_sizes)

        vocabulary = re.findall(r"[^\W\d_]+", fold(context + "\n" + customer + "\n" + self.shop_info))
        words = word_count(answer)
        known = warranty_months(context + "\n" + self.shop_info)
        bad_warranty = sorted(m for m in warranty_months(answer) if m not in known)
        return GuardReport(bad_prices, bad_sizes, english_words(answer, vocabulary),
                           promises(answer, self.shop_info, context),
                           check_claims(answer, compute_facts(products)), words if words > MAX_WORDS else 0,
                           bad_warranty, invented_contact(answer, self.shop_info), unpriced_mentions(answer, products),
                           service_claims(answer, self.shop_facts, customer_texts[-1] if customer_texts else "")
                           + carry_on_claims(answer) + hours_claims(answer, self.shop_info),
                           INTERNAL_ID.findall(answer or ""),
                           unsourced_colors(answer, context + "\n" + customer + "\n" + self.shop_info))


def correction_note(report: GuardReport) -> str:
    return (
        "Câu trả lời vừa rồi có lỗi: " + "; ".join(report.problems()) + ". "
        "Hãy viết lại câu trả lời cho khách: chỉ dùng đúng giá và size có trong danh sách sản phẩm, "
        "không dùng từ tiếng Anh, không tự nêu thời gian bảo hành ngoài dữ liệu, thông tin về shop (giao hàng, phí ship, "
        "thanh toán, địa chỉ, đổi trả) chỉ đúng như THÔNG TIN CỬA HÀNG, không hứa gửi ảnh, giảm giá, nhận/giữ đơn, gọi điện, còn hàng hay thời gian giao "
        "(việc đó nhân viên làm: mời khách nhắn \"gặp nhân viên\"), so sánh đúng theo phần SỰ THẬT SO SÁNH, "
        "giữ đúng các quy tắc xưng hô và trình bày."
    )


HANDOFF_OFFER = 'Dạ phần này em chưa hỗ trợ được ạ, {address} nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.'



def _variants(p: RetrievedProduct) -> list[dict]:
    return p.metadata.get("variants") or [{"name": p.metadata.get("name", p.name), "price": p.metadata.get("price")}]


def safe_answer(products: Sequence[RetrievedProduct], address: str, search: Optional[SearchResult] = None,
                max_products: int = 3, max_lines: int = 3, handoff: bool = False) -> str:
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
