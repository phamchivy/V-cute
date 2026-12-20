"""Per-customer conversation state (P1-1): what the customer wants, what was shown, what is being discussed.

Phase F context bugs this replaces (the old code merged the last two user messages blindly):
- "shop chưa có vali màu hồng" repeated for 5 turns: a colour is a one-off constraint now; it applies to the turn that
  states it and to direct follow-ups about the same products, then expires;
- "đi 1 tuần nên mua size nào" after "vali vải 28in" answered 28: a newly stated trip length replaces the size slot;
- "T chưa bt" switched to balo: the topic (category) only changes when the customer names another category;
- "cái đó bảo hành bao lâu" ignored product 620: referents ("cái đó", "con đầu", "mẫu thứ 2", "con 620") resolve to
  the product in focus or to one of the products shown last.

The state is a plain dataclass stored as JSON per sender (StateStore.get_state / save_state).
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Optional, Sequence

from app.data.attributes import COLOR_LABELS, MATERIAL_LABELS, family_name, fold, format_price
from app.rag.query_parser import TRIP_LABELS, TRIP_LONG, TRIP_SHORT, TRIP_WEEK, QueryConstraints, parse

SESSION_GAP_S = 6 * 3600  # a message after 6 idle hours starts a new session (greeting allowed again)

PROFILE_SLOTS = ("purpose", "trip_days", "carry", "user", "priorities")  # about the customer: kept across topics
TOPIC_SLOTS = ("size", "material", "budget_min", "budget_max", "brand", "features")  # about the item: cleared on topic change
ONE_OFF_SLOTS = ("colors", "sort")  # this turn and its direct follow-ups only

PURPOSES = {
    "du hoc": r"\bdu hoc\b|\bdi hoc (?:o )?nuoc ngoai\b",
    "cong tac": r"\bcong tac\b|\bdi lam xa\b",
    "di hoc": r"\bdi hoc\b|\bden truong\b|\bhoc sinh\b|\bsinh vien\b",
    "du lich": r"\bdu lich\b|\bdi choi\b|\bnghi duong\b|\bphuot\b|\bve que\b|\bdi bien\b",
    "xuat khau lao dong": r"\bxuat khau lao dong\b|\bxkld\b|\bdi lao dong\b",
}
CARRY = {"xach tay": r"\bxach tay\b|\blen may bay\b|\bcabin\b|\bmang len may bay\b|"
                     r"\b(?:size|co|loai|vali|mau) (?:nho|be|mini)\b",
         "ky gui": r"\bky gui\b|\b(?:size|co|loai|vali) (?:lon|to|dai)\b"}
USERS = {"tre em": r"\btre em\b|\bcho (?:be|con|chau)\b|\bcon (?:gai|trai)\b|\bbe (?:gai|trai)\b|\bem be\b",
         "nguoi lon": r"\bnguoi lon\b"}
PRIORITIES = {
    "nhe": r"\bnhe\b",
    "ben": r"\bben\b|\bchac chan\b|\bchac\b|\bchat luong\b|\bxai lau\b",
    "chong vo": r"\bchong (?:vo|be|va dap|soc)\b|\bso (?:vo|be|bi vo|bi be|hong)\b|\bbi vo\b|\bva dap\b",
    "re": r"\bre\b|\bgia tot\b|\btiet kiem\b|\bsinh vien\b",
    "dep": r"\bdep\b|\bxinh\b|\bthoi trang\b|\bsang\b",
}
BRANDS = {"TravelKing": r"\btravel ?king\b|\btvk\b", "Uzo": r"\buzo\b", "Pika": r"\bpika\b",
          "Marcello": r"\bmarcello\b", "Hùng Phát": r"\bhung phat\b"}
_DAYS = re.compile(r"\b(\d{1,2}|mot|hai|ba|bon|nam|sau|bay|muoi)\s*(ngay|dem|tuan|thang)\b")
_NUMBER_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "muoi": 10}
_NOT_A_TRIP = re.compile(r"\b(?:giao|ship|nhan hang|bao hanh|doi tra|tra hang|mat may ngay|bao lau)\b")
_ASKS_SIZE = re.compile(r"\b(?:size|kich (?:co|thuoc)|bao nhieu inch|may inch)\s*(?:nao|gi|bao nhieu|may)\b|"
                        r"\bnen (?:mua|chon|lay|dung) (?:size|co|loai) (?:nao|gi)\b")

# what clears a slot: "không cần màu đó nữa", "màu nào cũng được", "bỏ qua size"
_DROP = {
    "colors": r"\b(?:khong can|bo|khong quan trong|sao cung duoc|nao cung duoc|gi cung duoc)\b.{0,12}\bmau\b|"
              r"\bmau (?:nao|gi) cung (?:duoc|dc|ok)\b",
    "size": r"\b(?:khong can|bo)\b.{0,8}\bsize\b|\bsize (?:nao|gi) cung (?:duoc|dc)\b",
    "material": r"\b(?:khong can|bo)\b.{0,8}\bchat lieu\b|\bchat lieu (?:nao|gi) cung (?:duoc|dc)\b",
    "budget": r"\b(?:khong can|bo)\b.{0,8}\b(?:gia|tam gia|ngan sach)\b|\bgia (?:nao|bao nhieu) cung (?:duoc|dc)\b",
}
_LIGHT = re.compile(r"\b(?:loai|mau|cai|con|chiec|vali) (?:nao )?nhe\b|\bnhe (?:nhat|hon|nhe)\b|\bsieu nhe\b|\bcho nhe\b")
_RESET = re.compile(r"\b(?:tim lai tu dau|lam lai tu dau|bat dau lai|tu van lai tu dau|reset|xoa het)\b")

# referents
_THIS = re.compile(r"\b(?:cai|mau|con|chiec|loai|san pham|em|sp)\s+(?:do|nay|kia|ay|vua roi|vua nay|tren|vua gui|ban nay|luc nay)\b|"
                   r"\b(?:no|mau vua roi|cai vua roi)\b")
_ORDINAL = re.compile(r"\b(?:cai|mau|con|chiec|loai|san pham|so|sp)\s*(?:thu\s*)?(nhat|dau tien|dau|1|hai|2|ba|3|cuoi cung|cuoi)\b"
                      r"(?!\s*(?:tuoi|thang|ngay|nam|inch|kg|trieu|tr|k)\b)")
_ORDINAL_INDEX = {"nhat": 0, "dau tien": 0, "dau": 0, "1": 0, "hai": 1, "2": 1, "ba": 2, "3": 2, "cuoi": -1, "cuoi cung": -1}
# a model number anywhere: "con 620", "vali vải 022", "M602", "so sánh 620 với 2103" (not "500k", "300 nghìn", "2 kg")
_CODE = re.compile(r"(?<![\w.,/-])([a-z]{1,4}-?\d{3,4}|\d{3,4})(?![\w.,/-])"
                   r"(?!\s*(?:k|nghin|ngan|trieu|tr|d|dong|vnd|kg|g|gr|gram|cm|mm|ml|l|lit|inch|in|ngay|nam|thang)\b)")
_FOLLOWUP_CUE = re.compile(
    r"\b(?:con (?:mau|size|loai|co)|thi sao|gia|bao nhieu tien|mau|nang|nhe|bao hanh|size|kich thuoc|chat lieu|"
    r"khac khong|nua khong|link|dung duoc|chua duoc|may kg)\b")


@dataclass
class Reference:
    kind: str  # "focus" | "ordinal" | "code"
    product_id: str = ""  # resolved product (family) id, "" when it could not be resolved
    code: str = ""  # the model number the customer named ("620"), for a catalog lookup
    codes: tuple[str, ...] = ()  # every model number named ("so sánh 620 với 2103")
    ambiguous: bool = False  # "cái đó" after several products: taken as the first one shown (the main pick)


@dataclass
class ConversationState:
    profile: dict[str, Any] = field(default_factory=dict)
    set_at: dict[str, int] = field(default_factory=dict)  # slot -> turn it was last stated or confirmed
    topic: str = ""  # category being discussed: vali | balo | tui | phukien | ""
    notified: dict[str, float] = field(default_factory=dict)  # intent -> time staff were last alerted (P1-6)
    shown: list[str] = field(default_factory=list)  # product (family) ids shown in the last answer, in order
    shown_names: list[str] = field(default_factory=list)
    focus: str = ""  # product (family) id under discussion
    focus_name: str = ""
    turn_count: int = 0
    clarify_count: int = 0  # clarifying questions in a row
    last_intent: str = ""
    last_ts: float = 0.0
    session_start_turn: int = 1

    # -- persistence -----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[dict[str, Any]]) -> "ConversationState":
        data = dict(data or {})
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    # -- queries ---------------------------------------------------------------------------------------------
    @property
    def first_turn_of_session(self) -> bool:
        return self.turn_count == self.session_start_turn

    def slot(self, name: str, default: Any = None) -> Any:
        return self.profile.get(name, default)


@dataclass
class TurnUpdate:
    """What one customer message changed, and the constraints to search with this turn."""

    constraints: QueryConstraints
    followup: bool = False
    topic_changed: bool = False
    reference: Optional[Reference] = None
    dropped: tuple[str, ...] = ()
    reset: bool = False
    asks_size: bool = False
    parsed: QueryConstraints = field(default_factory=QueryConstraints)  # what the message itself says


# -- extraction ----------------------------------------------------------------------------------------------
def trip_days(text: str) -> Optional[int]:
    """'đi 1 tuần' -> 7, '3 ngày 2 đêm' -> 3, 'du học' -> 30; None when no trip length is stated."""
    t = fold(text)
    if _NOT_A_TRIP.search(t):
        return None
    m = _DAYS.search(t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS[m.group(1)]
        return n * {"ngay": 1, "dem": 1, "tuan": 7, "thang": 30}[m.group(2)]
    if re.search(r"\bdu hoc\b|\bdinh cu\b|\bxuat khau lao dong\b|\bdai ngay\b|\bnua thang\b", t):
        return 30
    if re.search(r"\bcuoi tuan\b|\bngan ngay\b", t):
        return 2
    return None


def trip_sizes(days: Optional[int]) -> tuple[float, ...]:
    if days is None:
        return ()
    return TRIP_SHORT if days <= 3 else TRIP_WEEK if days <= 7 else TRIP_LONG


ADULT_PURPOSES = ("du hoc", "cong tac")


def _first(patterns: dict[str, str], t: str) -> str:
    return next((key for key, pattern in patterns.items() if re.search(pattern, t)), "")


def extract_profile(text: str) -> dict[str, Any]:
    """Customer-profile slots stated in `text` (only those present)."""
    t = fold(text)
    out: dict[str, Any] = {}
    for name, patterns in (("purpose", PURPOSES), ("carry", CARRY), ("user", USERS), ("brand", BRANDS)):
        value = _first(patterns, t)
        if value:
            out[name] = value
    if out.get("user") == "tre em" and out.get("purpose") in ADULT_PURPOSES:
        del out["user"]  # "vali cho con gái đi du học": a grown-up child, not a kids' suitcase (P1-5 live check)
    days = trip_days(text)
    if days is not None:
        out["trip_days"] = days
    priorities = [key for key, pattern in PRIORITIES.items() if re.search(pattern, t)]
    if priorities:
        out["priorities"] = priorities
    return out


_MATERIAL_WORDS = re.compile(r"\b(?:vai|nhua|abs|pc|pp|khung nhom|nhom|da)\b")


def _several_materials(t: str) -> bool:
    found = {m.group(0) for m in _MATERIAL_WORDS.finditer(t)}
    if "khung nhom" in found:
        found.discard("nhom")
    return len(found) >= 2


def find_reference(text: str, state: ConversationState) -> Optional[Reference]:
    """'cái đó' -> focus (or the only product shown); 'mẫu thứ 2' -> shown[1]; 'con 620' -> the shown product with
    that model number, or a code to look up in the catalog."""
    t = fold(text)
    codes = tuple(dict.fromkeys(m.group(1) for m in _CODE.finditer(t)))
    if codes:
        code = codes[0]
        for pid, name in zip(state.shown, state.shown_names):
            if len(codes) == 1 and re.search(rf"(?<![\w-]){re.escape(code)}(?![\w])", fold(name)):
                return Reference("code", pid, code, codes=codes)
        if len(codes) == 1 and state.focus and re.search(rf"(?<![\w-]){re.escape(code)}(?![\w])", fold(state.focus_name)):
            return Reference("code", state.focus, code, codes=codes)
        return Reference("code", "", code, codes=codes)
    m = _ORDINAL.search(t)
    if m and state.shown:
        index = _ORDINAL_INDEX[m.group(1) or m.group(2)]
        if index < len(state.shown):
            return Reference("ordinal", state.shown[index])
    if _THIS.search(t):
        if state.focus:
            return Reference("focus", state.focus)
        if len(state.shown) == 1:
            return Reference("focus", state.shown[0])
        if state.shown:
            return Reference("focus", state.shown[0], ambiguous=True)  # the main pick of the last answer
    return None


# -- update rules ----------------------------------------------------------------------------------------------
def _is_followup(text: str, parsed: QueryConstraints, reference: Optional[Reference], state: ConversationState) -> bool:
    """A direct follow-up about the products just discussed: a referent, or a short question that names no new
    category / material / size / feature ("màu gì z", "còn size khác không", "giá sao")."""
    if reference is not None and (reference.product_id or reference.kind != "code"):
        return True
    if not (state.shown or state.focus):
        return False
    if parsed.category and parsed.category != state.topic:
        return False
    if parsed.material or parsed.size_inch is not None or parsed.features or parsed.price_max or parsed.price_min:
        return False
    t = fold(text)
    return len(t.split()) <= 8 and bool(_FOLLOWUP_CUE.search(t))


def update(state: ConversationState, text: str, now: Optional[float] = None) -> TurnUpdate:
    """Apply one customer message to `state` (in place) and return the constraints for this turn's search."""
    now = time.time() if now is None else now
    if state.last_ts and now - state.last_ts > SESSION_GAP_S:
        state.session_start_turn = state.turn_count + 1
    state.turn_count += 1
    state.last_ts = now
    turn = state.turn_count
    t = fold(text)
    parsed = parse(text)

    if _RESET.search(t):
        keep = {k: v for k, v in state.profile.items() if k in ("user",)}
        state.profile, state.set_at, state.topic = keep, {k: turn for k in keep}, ""
        state.shown, state.shown_names, state.focus, state.focus_name = [], [], "", ""
        return TurnUpdate(QueryConstraints(), reset=True)

    dropped = tuple(slot for slot, pattern in _DROP.items() if re.search(pattern, t))
    for slot in dropped:
        for name in ("budget_min", "budget_max") if slot == "budget" else (slot,):
            state.profile.pop(name, None)
            state.set_at.pop(name, None)

    reference = find_reference(text, state)
    topic_changed = bool(parsed.category and state.topic and parsed.category != state.topic)
    if topic_changed:
        for name in (*TOPIC_SLOTS, *ONE_OFF_SLOTS):
            state.profile.pop(name, None)
            state.set_at.pop(name, None)
        state.shown, state.shown_names, state.focus, state.focus_name = [], [], "", ""
        reference = None
    followup = _is_followup(text, parsed, reference, state)
    if parsed.category:
        state.topic = parsed.category

    def put(name: str, value: Any) -> None:
        state.profile[name] = value
        state.set_at[name] = turn

    profile = extract_profile(text)
    for name, value in profile.items():
        put(name, value)
    asks_size = bool(_ASKS_SIZE.search(t))
    if "trip_days" in profile and parsed.size_inch is None:
        # a new trip length makes the old size answer stale ("1 tuần nên size nào" after "vali vải 28in")
        state.profile.pop("size", None)
        state.set_at.pop("size", None)
    if asks_size and parsed.size_inch is None:
        state.profile.pop("size", None)
    if parsed.size_inch is not None:
        put("size", parsed.size_inch)
    if parsed.material and not _several_materials(t):
        put("material", parsed.material)  # "khung nhôm vs vali vải" compares, it does not choose
    if parsed.price_min is not None or parsed.price_max is not None:
        put("budget_min", parsed.price_min)
        put("budget_max", parsed.price_max)
    if parsed.features:
        put("features", list(parsed.features))
    if parsed.colors:
        put("colors", list(parsed.colors))
    if not parsed.sort and _LIGHT.search(t):
        parsed = replace(parsed, sort="weight_asc")  # "loại nhẹ" (Phase F): lightest first
    if parsed.sort:
        put("sort", parsed.sort)
    # one-off constraints live on through a chain of direct follow-ups only
    for name in ONE_OFF_SLOTS:
        if name in state.profile and state.set_at.get(name) != turn:
            if followup and state.set_at.get(name) == turn - 1:
                state.set_at[name] = turn
            else:
                state.profile.pop(name, None)
                state.set_at.pop(name, None)

    return TurnUpdate(constraints_for(state, parsed), followup=followup, topic_changed=topic_changed,
                      reference=reference, dropped=dropped, asks_size=asks_size, parsed=parsed)


def restore_slot(state: ConversationState, turn: TurnUpdate, name: str, value: Any, set_at: Optional[int]) -> TurnUpdate:
    """Put a slot back as it was before this turn (the message's own constraint still applies to this turn)."""
    if value is None:
        state.profile.pop(name, None)
        state.set_at.pop(name, None)
    else:
        state.profile[name] = value
        state.set_at[name] = set_at if set_at is not None else state.turn_count
    return turn


def apply_slots(state: ConversationState, turn: TurnUpdate, slots: dict[str, Any]) -> TurnUpdate:
    """Add what the router model understood and the rules missed (P1-2). Rules win: a slot the message already set
    is kept; the model never sets numbers or the material. A category from the model opens a topic only when there
    is none."""
    if not slots:
        return turn
    now = state.turn_count
    parsed = turn.parsed
    for name in ("purpose", "carry", "user", "brand", "priorities"):
        if name in slots and state.set_at.get(name) != now:
            if name == "user" and slots[name] == "tre em" and state.profile.get("purpose") in ADULT_PURPOSES:
                continue  # "vali cho con gái đi du học": the model read "con" as a child (live check, P1-5)
            state.profile[name] = slots[name]
            state.set_at[name] = now
    # no material from the model: it is a hard filter, and the model copied the material of the product just shown
    # into its slots (live replay: "vải" appeared without the customer saying it)
    if slots.get("category") and not state.topic:
        state.topic = slots["category"]
    return replace(turn, constraints=constraints_for(state, parsed))


def constraints_for(state: ConversationState, parsed: QueryConstraints) -> QueryConstraints:
    """The search constraints of this turn: what the message says, completed from the state."""
    p = state.profile
    days = p.get("trip_days")
    sizes = trip_sizes(days) if days is not None else parsed.trip_sizes
    if not sizes and p.get("carry") and p.get("size") is None and parsed.size_inch is None:
        sizes = TRIP_SHORT if p["carry"] == "xach tay" else TRIP_LONG  # "size nhỏ" / "ký gửi": soft size ranking
    budget = (p.get("budget_min"), p.get("budget_max"))
    return replace(
        parsed,
        category=parsed.category or state.topic or None,
        material=parsed.material or p.get("material"),
        size_inch=parsed.size_inch if parsed.size_inch is not None or parsed.size_cmp else p.get("size"),
        # a colour filters only the turn that states it; on follow-ups it stays a preference in the profile, so the
        # bot does not repeat "shop chưa có màu hồng" every turn (Phase F)
        colors=parsed.colors,
        features=tuple(dict.fromkeys([*(p.get("features") or ()), *parsed.features])),
        price_min=parsed.price_min if parsed.price_min is not None or parsed.price_max is not None else budget[0],
        price_max=parsed.price_max if parsed.price_min is not None or parsed.price_max is not None else budget[1],
        sort=p.get("sort"),
        trip_sizes=sizes,
        trip=TRIP_LABELS.get(sizes, parsed.trip) if sizes else parsed.trip,
    )


def record_shown(state: ConversationState, products: Sequence[tuple[str, str]], focus: Optional[tuple[str, str]] = None) -> None:
    """Remember the products of the answer just sent ((id, name) in display order); one product becomes the focus."""
    if products:
        state.shown = [pid for pid, _ in products]
        state.shown_names = [name for _, name in products]
    if focus:
        state.focus, state.focus_name = focus
    elif len(products) == 1:
        state.focus, state.focus_name = products[0]


def profile_summary(state: ConversationState) -> str:
    """One Vietnamese line for the prompt: what we know about the customer's need."""
    p = state.profile
    parts = []
    labels = {"du hoc": "đi du học", "cong tac": "đi công tác", "di hoc": "đi học", "du lich": "đi du lịch",
              "xuat khau lao dong": "đi xuất khẩu lao động"}
    if p.get("purpose"):
        parts.append(f"mục đích: {labels.get(p['purpose'], p['purpose'])}")
    if p.get("trip_days"):
        parts.append(f"đi khoảng {p['trip_days']} ngày")
    if p.get("carry"):
        parts.append("mang " + ("xách tay lên máy bay" if p["carry"] == "xach tay" else "ký gửi"))
    if p.get("user") == "tre em":
        parts.append("cho trẻ em")
    if state.topic:
        parts.append(f"đang xem: {state.topic.replace('tui', 'túi').replace('phukien', 'phụ kiện')}")
    if p.get("size"):
        parts.append(f"size {int(p['size']) if p['size'] == int(p['size']) else p['size']} inch")
    if p.get("material"):
        parts.append(f"chất liệu {MATERIAL_LABELS.get(p['material'], p['material'])}")
    if p.get("budget_max"):
        parts.append(f"ngân sách tới {format_price(p['budget_max'])}")
    if p.get("brand"):
        parts.append(f"hãng {p['brand']}")
    priorities = {"nhe": "nhẹ", "ben": "bền", "chong vo": "chống vỡ", "re": "giá rẻ", "dep": "đẹp"}
    if p.get("priorities"):
        parts.append("ưu tiên " + ", ".join(priorities.get(x, x) for x in p["priorities"]))
    return "; ".join(parts)


_MODEL_CODE = re.compile(r"(?<![\w-])([a-z]{0,4}-?\d{3,4}[a-z]?)(?![\w])")


def mentioned(text: str, products: Sequence[Any]) -> list[tuple[str, str]]:
    """(id, name) of the products the answer names (by model number, else by name), in the order they appear."""
    folded = fold(text)
    found = []
    for p in products:
        pos = -1
        for code in _MODEL_CODE.findall(fold(p.name)):
            m = re.search(rf"(?<![\w-]){re.escape(code)}(?![\w])", folded)
            if m:
                pos = m.start()
                break
        if pos < 0:
            pos = folded.find(fold(family_name(p.name)))
        if pos >= 0:
            found.append((pos, p.id, p.name))
    return [(pid, name) for _, pid, name in sorted(found, key=lambda x: x[0])]


def state_note(state: ConversationState, turn: TurnUpdate, referred: Sequence[Any] = ()) -> str:
    """What the conversation established, for the prompt: the product(s) being asked about, the known needs."""
    notes = []
    if len(referred) == 1:
        which = " – mẫu đầu tiên em vừa gửi" if turn.reference and turn.reference.ambiguous else ""
        notes.append(f"KHÁCH ĐANG HỎI VỀ SẢN PHẨM: {referred[0].name} (sản phẩm khách vừa nhắc tới{which}). "
                     "Trả lời đúng về sản phẩm này, không giới thiệu mẫu khác nếu khách không hỏi.")
    elif referred:
        names = ", ".join(p.name for p in referred)
        notes.append(f"KHÁCH ĐANG HỎI VỀ CÁC SẢN PHẨM: {names}. Trả lời đúng về các sản phẩm này.")
    elif turn.reference and turn.reference.code:
        notes.append(f"Khách nhắc tới mẫu {turn.reference.code.upper()}.")
    summary = profile_summary(state)
    if summary:
        notes.append(f"NHU CẦU KHÁCH ĐÃ NÓI: {summary}.")
    colors = state.profile.get("colors")
    if colors and not turn.constraints.colors:
        labels = ", ".join(COLOR_LABELS.get(c, c) for c in colors)
        notes.append(f"Khách thích màu {labels} (đã nói ở tin trước; không nhắc lại chuyện shop có hay không có màu đó).")
    return "\n".join(notes)
