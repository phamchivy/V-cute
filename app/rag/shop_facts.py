"""Statements about the shop checked against config/shop_info.md (P1-0).

Phase F: the model said "ship 2-3 ngày" and "shop ở Hà Nội" with no shop information at all. Now that the shop
information exists, every statement about delivery times, free shipping, payment methods, the shop's location,
returns and checking goods must match it; topics marked "(chưa có)" must not be answered with a made-up policy; the
creator / manager is named only when the customer asks about it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.data.attributes import fold

_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
_SPAN = re.compile(r"\b(\d{1,2})(?:\s*(?:-|den|toi)\s*(\d{1,2}))?\s*(ngay|gio|tieng|tuan)\b")
_SHIP_CONTEXT = re.compile(r"\b(?:giao|ship|nhan (?:duoc )?hang|van chuyen|chuyen phat|toi tay|den tay)\b")
_RETURN_CONTEXT = re.compile(r"\b(?:doi tra|doi hang|tra hang|hoan tien|doi moi|doi sang)\b")
_NO_INFO = re.compile(r"\b(?:chua co thong tin|khong co thong tin|chua ro|chua nam|chua chac|nhan vien)\b")
_NEGATED = re.compile(r"\b(?:khong|chua|chang|ko)\b")
_FREE_SHIP = re.compile(r"\b(?:mien phi (?:ship|giao hang|van chuyen|phi ship)|freeship|free ship|khong mat phi ship)\b")
PAYMENTS = {
    "cod": r"\bcod\b|thanh toan khi nhan hang|nhan hang (?:roi |moi )?(?:thanh toan|tra tien)",
    "chuyen khoan": r"\bchuyen khoan\b|\bck\b",
    "the": r"\b(?:quet the|thanh toan (?:bang |qua )?the|the tin dung|the ngan hang|visa|mastercard)\b",
    "tra gop": r"\btra gop\b",
    "vi dien tu": r"\b(?:momo|zalopay|zalo pay|vnpay|vi dien tu|shopeepay)\b",
}
PROVINCES = {
    "ha noi": r"\bha noi\b|\bhn\b",
    "ho chi minh": r"\bho chi minh\b|\bhcm\b|\bsai gon\b|\bsg\b",
    "hai phong": r"\bhai phong\b", "da nang": r"\bda nang\b", "can tho": r"\bcan tho\b", "hue": r"\bhue\b",
    "nha trang": r"\bnha trang\b", "vung tau": r"\bvung tau\b", "binh duong": r"\bbinh duong\b",
    "dong nai": r"\bdong nai\b", "bac ninh": r"\bbac ninh\b", "quang ninh": r"\bquang ninh\b",
}
_SHOP_LOCATION = re.compile(r"\b(?:shop|cua hang|ben em|chi nhanh|kho)\b(?:\s+\w+){0,3}?\s+(?:o|tai|nam o|co dia chi)\b")
# topic -> what a made-up answer looks like; checked only when the shop information marks the topic "(chưa có)"
UNKNOWN_TOPICS = {
    "doi tra": r"\b(?:doi tra|doi hang|tra hang|hoan tien)\b",
    "kiem tra hang": r"\b(?:kiem tra hang|xem hang|dong kiem|mo hang)\b",
}
_CREATOR_LINE = re.compile(r"(?:quản lý|tạo ra)[^\n]*?:\s*([^.(\n]+)")
_ASKS_CREATOR = re.compile(r"\b(?:ai (?:tao|lam|lap|viet|quan ly|phat trien|dung|so huu)|nguoi (?:tao|lam|quan ly)|"
                           r"chu (?:shop|cua hang|page)|tac gia|cha de|me de|tao ra (?:ban|em|bot)|admin la ai|"
                           r"(?:duoc )?tao (?:boi|ra boi) ai|ai (?:da )?tao ra)\b")


def fold_lines(text: str) -> list[str]:
    """`fold()` per line (fold itself joins lines)."""
    return [fold(line) for line in (text or "").split("\n")]


def _key(a: str, b: str | None, unit: str) -> tuple[int, int, str]:
    unit = "gio" if unit == "tieng" else unit
    return int(a), int(b or a), unit


@dataclass
class ShopFacts:
    text: str = ""
    folded: str = ""
    durations: set[tuple[int, int, str]] = field(default_factory=set)
    free_ship: bool = False  # the shop information offers free shipping somewhere / on some condition
    free_ship_regions: set[str] = field(default_factory=set)  # empty with free_ship: no region limit stated
    payments: set[str] = field(default_factory=set)
    address_regions: set[str] = field(default_factory=set)
    unknown: set[str] = field(default_factory=set)
    creator: str = ""

    @classmethod
    def parse(cls, shop_info: str) -> "ShopFacts":
        folded = fold(shop_info)
        facts = cls(text=shop_info or "", folded=folded)
        for line in fold_lines(shop_info):
            if _SHIP_CONTEXT.search(line) or _RETURN_CONTEXT.search(line) or "thoi gian" in line:
                facts.durations |= {_key(*m.groups()) for m in _SPAN.finditer(line)}
            if "mien phi" in line or "freeship" in line:
                facts.free_ship = True
                facts.free_ship_regions |= {k for k, p in PROVINCES.items() if re.search(p, line)}
            if re.search(r"\bthanh toan\b|\bcod\b", line):
                facts.payments |= {k for k, p in PAYMENTS.items() if re.search(p, line)}
            if re.search(r"\b(?:cua hang|dia chi)\b", line):
                facts.address_regions |= {k for k, p in PROVINCES.items() if re.search(p, line)}
            if "(chua co)" in line:
                facts.unknown |= {t for t in UNKNOWN_TOPICS if t in line}
        m = _CREATOR_LINE.search(shop_info or "")
        if m:
            facts.creator = m.group(1).strip()
        return facts

    @property
    def present(self) -> bool:
        return bool(self.text.strip())


def service_claims(answer: str, facts: ShopFacts, question: str = "") -> list[str]:
    """Statements in `answer` about delivery, payment, location, returns or the creator that the shop information
    does not support. Without shop information nothing is checked here (the promise check covers that case)."""
    if not facts.present or not answer:
        return []
    found: list[str] = []
    for sentence in _SENTENCE.findall(answer):
        f = fold(sentence)
        if _SHIP_CONTEXT.search(f) or _RETURN_CONTEXT.search(f):
            for m in _SPAN.finditer(f):
                if _key(*m.groups()) not in facts.durations:
                    found.append(f"thời gian \"{m.group(0)}\" không có trong thông tin cửa hàng")
        for m in _FREE_SHIP.finditer(f):
            if _NEGATED.search(f[: m.start()][-25:]):
                continue
            if not facts.free_ship:
                found.append("nói miễn phí ship nhưng thông tin cửa hàng không có")
            elif facts.free_ship_regions and not any(re.search(PROVINCES[r], f) for r in facts.free_ship_regions):
                regions = ", ".join(sorted(facts.free_ship_regions))
                found.append(f"miễn phí ship chỉ áp dụng ở: {regions}")
        for key, pattern in PAYMENTS.items():
            m = re.search(pattern, f)
            if m and key not in facts.payments and not _NEGATED.search(f[: m.start()][-25:]):
                found.append(f"cách thanh toán \"{m.group(0)}\" không có trong thông tin cửa hàng")
        m = _SHOP_LOCATION.search(f)
        if m and facts.address_regions:
            named = {k for k, p in PROVINCES.items() if re.search(p, f[m.end():m.end() + 40])}
            wrong = named - facts.address_regions
            if wrong:
                found.append("địa chỉ shop sai (shop ở: " + ", ".join(sorted(facts.address_regions)) + ")")
        if not _NO_INFO.search(f):
            # "(chưa có)" means the bot has no information, not that the shop has no such policy: "shop chưa hỗ
            # trợ đổi trả" is as invented as "đổi trả trong 7 ngày"
            for topic in facts.unknown:
                if re.search(UNKNOWN_TOPICS[topic], f):
                    found.append(f"thông tin cửa hàng chưa có mục \"{topic}\": nói em chưa có thông tin, mời gặp nhân viên")
    if facts.creator and fold(facts.creator) in fold(answer) and not _ASKS_CREATOR.search(fold(question)):
        found.append("nhắc tên người tạo/quản lý khi khách không hỏi")
    return list(dict.fromkeys(found))


# shop_info line that answers a fixed question (P1-8: the model once answered "shop ở đâu" without the address)
_FACT_LINES = {"address": r"\bcua hang\b|\bdia chi\b", "hours": r"\btruc\b|\bgio (?:mo cua|lam viec)\b",
               "contact": r"\bhotline\b"}
_FACT_TEXT = {"address": "Cửa hàng của shop ở {v} ạ.", "hours": "Nhân viên shop trực chat {v} ạ.",
              "contact": "Hotline của shop: {v} ạ."}


def fact_value(shop_info: str, topic: str) -> str:
    """The bold value of the shop_info line for `topic` ("Ngõ 5 Hoàng Quốc Việt, Hà Nội"), or ""."""
    pattern = _FACT_LINES.get(topic)
    if not pattern:
        return ""
    for line in (shop_info or "").splitlines():
        if re.search(pattern, fold(line)) and "(chua co)" not in fold(line):
            bold = re.findall(r"\*\*(.+?)\*\*", line)
            if bold:
                return bold[-1].strip()
    return ""


def complete_fact(answer: str, shop_info: str, topic: str) -> str:
    """Append the shop's own fact line when a shop question was answered without it."""
    value = fact_value(shop_info, topic)
    if not value or fold(value) in fold(answer):
        return answer
    line = _FACT_TEXT[topic].format(v=value)
    return f"{answer.rstrip()}\n{line}" if answer.strip() else "Dạ " + line[0].lower() + line[1:]


ASKS_CREATOR = _ASKS_CREATOR  # used by the dialogue policy (identity answers)
