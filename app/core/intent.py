"""Intent + slot understanding (P1-2): rules first, one LLM call when the rules are unsure.

Phase F: every message got the same treatment (search, list 3 products), even "bạn là ai", "xin chào", ":)))".
The dialogue policy (P1-3) needs to know what the customer is doing. Here:

- `rule_intent()` classifies with patterns and says whether it is sure (greetings, identity, shop questions,
  price, photo, order ... are easy; "Mình sợ nó bị vỡ lúc di chuyển ở sân bay ý ><" is not);
- `IntentRouter.understand()` asks the router model for strict JSON (`intent`, `slots`, `references`, `asks_list`)
  only when the rules are unsure (mode `auto`; `always` / `off` in config/models.yaml `llm.router.mode`).
  Invalid JSON, an unknown intent, a timeout → the rule result. Numbers (size, budget, trip length) always come from
  the rule parser; the model adds what rules miss (purpose, priorities, who it is for ...).
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

from app.core.conversation import _LIGHT
from app.data.attributes import fold
from app.llm.base import LLMClient, LLMError
from app.rag.query_parser import QueryConstraints, parse

log = logging.getLogger(__name__)

INTENTS = (
    "greeting", "identity", "capability", "smalltalk", "thanks", "bye", "need_advice", "product_search",
    "product_detail", "compare", "knowledge", "shop_info", "price", "photo", "discount", "order", "complaint",
    "confused", "handoff", "out_of_scope",
)
NO_PRODUCT_INTENTS = {"greeting", "identity", "capability", "smalltalk", "thanks", "bye", "shop_info", "complaint",
                      "confused", "handoff", "out_of_scope"}
LLM_SLOTS = {"category", "purpose", "trip_days", "carry", "size_inch", "material", "budget_max", "colors", "brand",
             "user", "priorities"}
_CATEGORIES = {"vali", "balo", "tui", "phukien"}
_MATERIALS = {"vai", "nhua", "abs", "pc", "pp", "nhom", "da"}
_PRIORITIES = {"nhe", "ben", "chong vo", "re", "dep"}


@dataclass
class Understanding:
    intent: str
    confident: bool = True
    weak: bool = False  # not sure, but a pattern pointed at this intent (kept in auto mode; the model adds slots)
    slots: dict[str, Any] = field(default_factory=dict)  # extra slots from the router model (never numbers)
    references: list[str] = field(default_factory=list)
    asks_list: bool = False
    source: str = "rules"  # rules | llm | rules (llm failed)
    llm_ms: float = 0.0
    topic: str = ""  # shop_info sub-topic: address | hours | shipping | payment | warranty | returns | wholesale | ...


# -- rules ---------------------------------------------------------------------------------------------------
def _any(t: str, *patterns: str) -> bool:
    return any(re.search(p, t) for p in patterns)


_GREETING = re.compile(r"^(?:xin chao|chao|hello+|hi+|helo+|hey|alo+|a lo|chao shop|shop oi|ad oi|em oi|ban oi|hii+)"
                       r"(?: (?:shop|ban|em|ad|admin|ca nha|moi nguoi|nhe|nha|a|ạ))*[ !.,~]*$")
_THANKS = r"\b(?:cam on|cam ơn|thank|thanks|tks|thanks you|camon|cảm ơn)\b"
_BYE = r"\b(?:tam biet|bye|bai bai|hen gap lai|chao nhe|pp)\b"
_IDENTITY = (r"\b(?:ban|em|bot|v-?cute|vcute) (?:la ai|la gi|ten (?:la )?gi|la nguoi|la bot|la robot|la may|that khong)\b",
             r"\bai (?:da )?(?:tao|lam|lap|viet|phat trien|dung|quan ly|so huu)\b|\b(?:tao|lam) (?:ra )?boi ai\b|\bchu (?:shop|page)\b",
             r"\bla ai (?:vay|the|day|z)?\??$", r"\bai la nguoi (?:tao|lam|lap|viet|phat trien)\b")
_CAPABILITY = (r"\b(?:lam|giup|ho tro|tra loi|tu van) (?:duoc )?(?:nhung )?(?:gi|cau (?:hoi )?(?:nao|gi)|viec (?:gi|nao)|nhung gi)\b",
               r"\b(?:lam|biet) duoc (?:nhung )?gi\b|\bcon lam duoc gi\b|\bco the (?:lam|giup|tra loi) (?:duoc )?(?:gi|nhung)\b")
_SHOP_TOPICS = {
    "address": r"\b(?:dia chi|o dau|cua hang|showroom|chi nhanh|den (?:xem|mua) truc tiep|ghe (?:shop|cua hang))\b",
    "shipping": r"\b(?:ship|giao (?:hang|ve|toi|den|tinh|tan noi)|van chuyen|phi ship|mat (?:may|bao lau)|bao lau (?:thi )?(?:nhan|toi|den)|may ngay)\b",
    "payment": r"\b(?:thanh toan|cod|chuyen khoan|tra tien|tra gop)\b",
    "warranty": r"\bbao hanh\b",
    "returns": r"\b(?:doi tra|doi hang|tra hang|hoan tien|doi size)\b",
    "hours": r"\b(?:gio (?:mo cua|lam viec|truc)|may gio|mo cua|lam viec (?:den|tu))\b",
    "contact": r"\b(?:hotline|so dien thoai|sdt|zalo|so dt)\b",
    "wholesale": r"\b(?:ban si|lay si|gia si|mua si|si le|so luong lon|dai ly)\b",
    "check": r"\bkiem tra hang\b|\bxem hang truoc\b|\bdong kiem\b",
}
_PRICE = (r"\b(?:gia|bao nhieu tien|nhieu tien|bao tien|bao gia|gia ca)\b(?! (?:re|tot|mem|si|hop ly)\b)",)
_PRICE_SEARCH = r"\b(?:duoi|tren|tam|khoang|tu|toi da|tro xuong|do lai|ngan sach)\b.{0,12}\d"
_PHOTO = (r"\b(?:gui|xem|co|chup|cho xem)\b.{0,20}\b(?:hinh|clip|video)\b", r"ảnh", r"\bhinh anh\b")
_DISCOUNT = (r"\b(?:giam gia|khuyen mai|sale|bot (?:gia|chut|duoc|cho)|voucher|uu dai|chiet khau|giam (?:duoc|them|chut))\b",)
_ORDER = (r"\b(?:dat (?:hang|mua|giup|ho|1|mot|luon|don|cho)|chot (?:don|cho|luon|mau)|len don|mua (?:luon|ngay|1 cai|mot cai)|"
          r"lay (?:1|mot|cai|mau|luon)|ship cho (?:minh|toi|em|chi|anh)|giao cho (?:minh|toi|em|chi|anh))\b",)
_WHEN = r"\b(?:may gio|gio nao|khi nao|luc nao|bao gio|tu may gio)\b"
_HANDOFF = r"\b(?:gap|noi chuyen voi|chat voi|can|goi) (?:nhan vien|nguoi that|admin|tu van vien|chu shop)\b|\bnhan vien truc\b"
_COMPLAINT = (r"\b(?:minh|toi|em|t|tui|tao) (?:dang )?hoi .{0,25} ma\b", r"\bkhong phai (?:cai|mau|y) (?:do|nay|toi|minh)\b",
              r"\b(?:sai roi|tra loi sai|khong dung|noi gi vay|khong lien quan|lac de|bot ngu|chan qua|k bat|khong bat|ko bat)\b",
              r"^o+\b", r"\bkhong hieu (?:gi|y)\b")
_CONFUSED = (r"^(?:t|toi|minh|em|tui)? ?(?:chua|khong|ko|k|hong) (?:biet|bt|ro|nghi ra|chac)\b", r"^(?:tuy|sao cung duoc|gi cung duoc)\b",
             r"^(?:hmm+|uhm+|um+|ừm+)$")
_EMOTE = re.compile(r"^[\s:;=)(\]\[dDpP><^_.?!~xX-]+$")
_KNOWLEDGE = (r"\b(?:nen|chon|lua chon) (?:mua )?(?:size|co|chat lieu|loai|hang|kich co|mau)(?: vali)? (?:nao|gi)\b",
              r"\bco gi (?:tot|hay|dac biet|noi bat)\b|\buu (?:diem|nhuoc diem)\b|\bnhuoc diem\b|\b(?:tai sao|vi sao|la sao)\b",
              r"\bla gi\b|\bthe nao la\b|\bco tac dung\b|\bkhac (?:nhau|gi)\b",
              r"\bhang nao\b|\bhang (?:gi|uy tin)\b|\bthuong hieu nao\b",
              r"\b(?:hot trend|xu huong|mau hot|dang hot|thinh hanh)\b",
              r"\b(?:bao quan|ve sinh|giat|lau chui|cach (?:chon|dung|xep|mo))\b",
              r"\bbao nhieu kg\b.{0,20}\b(?:may bay|xach tay|ky gui)\b|\b(?:mang|xach) len may bay duoc\b")
_AMONG_SHOWN = r"\b(?:cai|mau|con|loai) nao\b.{0,20}\bhon\b"  # "mẫu rẻ nhất trong đó" stays a sorted search
_COMPARE = (r"\bso sanh\b", r"\bvs\b|\bversus\b", r"\b(?:hay|voi|hoac)\b.{1,30}\b(?:tot hon|hon|nen chon|chon cai nao)\b",
            r"\bchon cai nao\b")
_NEED = (r"\btu van\b", r"\b(?:muon|can|dinh|tinh) (?:mua|tim|chon|sam)\b", r"\b(?:cho|tang) (?:con|be|me|bo|chong|vo|ban)\b",
         r"\bso (?:vo|be|hong|bi)\b|\bso\b.{0,15}\b(?:vo|be|mop|tray|hong)\b", r"\bchac chan\b|\bchat luong\b|\bben\b")
_OUT = (r"\b(?:thoi tiet|bong da|nau an|tinh toan|lap trinh|code|chinh tri|chung khoan|crypto|bitcoin|xo so|ve may bay|dat phong|khach san)\b",
        r"\bmua (?:v-?cute|ban|bot)\b|\bban (?:co )?(?:nguoi yeu|bao nhieu tuoi|an com)\b")
# "mau" is both "màu" (colour) and "mẫu" (model) once folded: colour is matched on the accented text
_DETAIL = (r"\b(?:mau sac|may mau|mau gi|size|kich thuoc|nang|trong luong|chat lieu|bao hanh|tinh nang|co tsa|khoa tsa|"
           r"banh xe|dung tich|chua (?:duoc )?bao nhieu|may kg|link)\b",)
_COLOUR_WORD = re.compile(r"\b(?:màu|mầu)\b")
_ASKS_LIST = r"\b(?:nhung (?:loai|mau|dong|hang)|cac (?:loai|mau|dong|hang)|co (?:nhung )?(?:loai|mau|dong) nao|liet ke|tat ca)\b"


def _has_constraints(c: QueryConstraints) -> bool:
    return bool(c.category or c.material or c.size_inch is not None or c.features or c.colors or c.price_max
                or c.price_min or c.sort or c.trip_sizes)


def shop_topic(text: str) -> str:
    t = fold(text)
    return next((name for name, pattern in _SHOP_TOPICS.items() if re.search(pattern, t)), "")


def rule_intent(text: str, *, has_shown: bool = False, has_reference: bool = False) -> Understanding:
    """Intent from patterns. `confident` is False when the message needs the router model."""
    t = fold(text)
    raw = (text or "").strip()
    c = parse(text)
    words = len(t.split())
    asks_list = bool(re.search(_ASKS_LIST, t))

    def sure(intent: str, **kw: Any) -> Understanding:
        return Understanding(intent, True, asks_list=asks_list, **kw)

    def unsure(intent: str, **kw: Any) -> Understanding:
        return Understanding(intent, False, weak=True, asks_list=asks_list, **kw)

    def guess(intent: str) -> Understanding:
        return Understanding(intent, False, weak=False, asks_list=asks_list)

    if not t or _EMOTE.match(raw):
        return sure("smalltalk")
    if re.search(_HANDOFF, t) and not re.search(_WHEN, t):
        return sure("handoff")  # "mấy giờ thì có nhân viên trực" asks about hours, it is no hand-off
    if _GREETING.match(t):
        return sure("greeting")
    if words <= 6 and re.search(_THANKS, t):
        return sure("thanks")
    if words <= 5 and re.search(_BYE, t):
        return sure("bye")
    if _any(t, *_IDENTITY) and not _has_constraints(c):
        return sure("identity")
    if _any(t, *_CAPABILITY) and not _has_constraints(c):
        return sure("capability")
    if _any(t, *_COMPLAINT):
        return sure("complaint")
    if words <= 6 and _any(t, *_CONFUSED):
        return sure("confused")
    if _any(t, *_OUT) and not _has_constraints(c):
        return unsure("out_of_scope")
    if _any(t, *_ORDER):
        return sure("order")
    if _any(t, *_DISCOUNT):
        return sure("discount")
    if _any(raw.lower(), _PHOTO[1]) or _any(t, _PHOTO[0], _PHOTO[2]):
        return sure("photo")
    topic = shop_topic(text)
    if topic and not (topic == "warranty" and (has_reference or has_shown)) and not _has_constraints(c):
        return sure("shop_info", topic=topic)
    if topic == "wholesale":
        return sure("shop_info", topic=topic)
    if _any(t, *_COMPARE):
        return sure("compare") if words <= 25 else unsure("compare")
    if _any(t, *_KNOWLEDGE):
        return unsure("knowledge")
    if _any(t, *_PRICE) and not re.search(_PRICE_SEARCH, t):
        return sure("price")
    if has_reference:
        return sure("product_detail")
    if _LIGHT.search(t):
        return sure("product_search")  # "loại nhẹ"
    if (has_shown and re.search(_AMONG_SHOWN, t)
            and not (c.category or c.material or c.size_inch or c.colors or c.price_max or c.price_min)):
        return sure("product_detail")  # "cái nào rẻ hơn" right after two balos: compare those, no new search
    if c.sort:
        return sure("product_search")  # "loại nào nhẹ nhất"
    if (has_shown and words <= 8 and (_any(t, *_DETAIL) or _COLOUR_WORD.search(raw.lower()))
            and not (c.category or c.material or c.size_inch or c.colors)):
        return sure("product_detail")
    if _has_constraints(c):
        if _any(t, *_NEED) and not (c.material or c.size_inch or c.features or c.price_max):
            return unsure("need_advice")
        return sure("product_search")
    if _any(t, *_NEED):
        return unsure("need_advice")
    return guess("smalltalk" if words <= 3 else "need_advice")


# -- router model ------------------------------------------------------------------------------------------------
def parse_json(text: str) -> Optional[dict[str, Any]]:
    """The first JSON object in `text` (code fences and chatter around it are ignored), or None."""
    if not text:
        return None
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        data = json.loads(text[start:i + 1])
                    except ValueError:
                        break
                    return data if isinstance(data, dict) else None
        start = text.find("{", start + 1)
    return None


def clean_slots(slots: Any) -> dict[str, Any]:
    """Keep only known slots with plausible values; numbers are dropped (the rule parser owns them)."""
    if not isinstance(slots, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in slots.items():
        if key not in LLM_SLOTS or value in (None, "", [], "null"):
            continue
        if key == "category" and str(value) in _CATEGORIES:
            out[key] = str(value)
        elif key == "material" and str(value) in _MATERIALS:
            out[key] = str(value)
        elif key == "priorities" and isinstance(value, list):
            values = [str(v) for v in value if str(v) in _PRIORITIES]
            if values:
                out[key] = values
        elif key == "purpose" and str(value) in ("du lich", "cong tac", "di hoc", "du hoc", "xuat khau lao dong"):
            out[key] = str(value)
        elif key == "carry" and str(value) in ("xach tay", "ky gui"):
            out[key] = str(value)
        elif key == "user" and str(value) in ("tre em", "nguoi lon"):
            out[key] = str(value)
        elif key == "brand" and isinstance(value, str) and len(value) <= 20:
            out[key] = value.strip()
    return out


class IntentRouter:
    def __init__(self, llm: Optional[LLMClient], prompt: str, mode: str = "auto"):
        self.llm = llm
        self.prompt = prompt
        self.mode = mode if llm is not None else "off"

    @classmethod
    def from_file(cls, llm: Optional[LLMClient], path: str | Path, mode: str = "auto") -> "IntentRouter":
        return cls(llm, Path(path).read_text(encoding="utf-8").strip(), mode)

    def understand(self, text: str, *, topic: str = "", shown_names: Sequence[str] = (), last_bot: str = "",
                   has_reference: bool = False) -> Understanding:
        rules = rule_intent(text, has_shown=bool(shown_names), has_reference=has_reference)
        if self.mode == "off" or (self.mode == "auto" and rules.confident):
            return rules
        context = [f"Đang xem: {topic or 'chưa rõ'}"]
        if shown_names:
            context.append("Sản phẩm vừa gửi: " + "; ".join(shown_names[:3]))
        if last_bot:
            context.append("Tin nhắn trước của V-Cute: " + last_bot[:220].replace("\n", " "))
        messages = [{"role": "system", "content": self.prompt},
                    {"role": "user", "content": "\n".join(context) + f"\nTin nhắn của khách: {text}"}]
        t = time.perf_counter()
        try:
            raw = self.llm.chat(messages)
        except LLMError as exc:
            log.warning("router failed, using rules", extra={"llm_provider": exc.provider, "error": exc.kind})
            rules.source = "rules (llm failed)"
            return rules
        ms = (time.perf_counter() - t) * 1000
        data = parse_json(raw)
        intent = str((data or {}).get("intent", "")).strip()
        if intent not in INTENTS:
            log.warning("router answer unusable, using rules", extra={"latency_ms": int(ms)})
            rules.source, rules.llm_ms = "rules (llm invalid)", ms
            return rules
        refs = data.get("references") or []
        if self.mode == "auto" and rules.weak:
            # a pattern already pointed at an intent: on Phase F the model was less accurate than that guess
            # ("mình lấy size 20" -> order), so keep the rule intent and take only the model's slots
            intent = rules.intent
        return Understanding(
            intent=intent,
            confident=True,
            slots=clean_slots(data.get("slots")),
            references=[str(r) for r in refs][:3] if isinstance(refs, list) else [],
            asks_list=bool(data.get("asks_list")) or rules.asks_list,
            source="rules+llm slots" if self.mode == "auto" and rules.weak else "llm",
            llm_ms=ms,
            topic=shop_topic(text) if intent == "shop_info" else "",
        )
