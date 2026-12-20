"""Dialogue policy (P1-3): per turn, deterministic, in code: retrieve or not, how many products, ask or answer.

Phase F: every message got ~3 products and the same closing line, the greeting was repeated, the actual question was
not answered. The model now writes within a plan decided here:

- greeting / identity / capability / thanks / bye: fixed texts (no model call, no products); greet only on the first
  turn of a session;
- smalltalk / shop_info / complaint / confused / discount / out_of_scope: the model answers, no products;
- need_advice (or a bare "vali" search) with the key slot missing: one short clarifying question, at most 2 in a row,
  then a recommendation with the assumption stated;
- product_search / need_advice with enough information: 1 main pick with a reason tied to the profile, optionally 1
  alternative; up to 3 only when the customer asks for a list;
- product_detail: about the product(s) referred to or just shown, no new products;
- knowledge / compare: answer first, then at most 1-2 examples;
- price / photo / order: about the product in focus, then hand-over to staff for what only staff can do;
- low budget: no premium material (aluminium frame) unless nothing else fits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from app.core.conversation import ConversationState, TurnUpdate
from app.core.intent import Understanding
from app.data.attributes import fold
from app.rag.shop_facts import ASKS_CREATOR, ShopFacts

MAX_CLARIFY = 2
LOW_BUDGET = 1_200_000  # VND: below this no aluminium frame / full aluminium suitcase
MID_BUDGET = 2_000_000  # below this no full aluminium suitcase
PREMIUM = {"nhom"}  # material groups that are premium (aluminium frame or body)


@dataclass
class Plan:
    intent: str
    products: str = "none"  # none | search | referred | shown
    max_products: int = 0  # products the answer may present
    candidates: int = 0  # products put in the prompt
    greet: bool = False
    instructions: list[str] = field(default_factory=list)
    clarify: str = ""  # slot asked about this turn
    clarify_text: str = ""  # the one question asked (structured answers use it verbatim, P1-8)
    template: str = ""  # fixed reply: no model call
    handoff_offer: bool = False  # end with the hand-over to staff
    budget_cap: str = ""  # low | mid: premium materials are dropped from the candidates
    knowledge: list[str] = field(default_factory=list)  # knowledge topics for the prompt (P1-4)
    assumption: str = ""
    show_all: bool = False  # a complete, short search result: every product is presented (widen_for_complete)

    def instruction_text(self) -> str:
        return "\n".join(f"- {line}" for line in self.instructions)


def _cap(address: str) -> str:
    return address[:1].upper() + address[1:]


# -- fixed texts ----------------------------------------------------------------------------------------------
def greeting_text(address: str, state: ConversationState) -> str:
    if state.first_turn_of_session:
        return (f"Dạ em chào {address}, em là V-Cute, trợ lý tư vấn của shop Vali giá tốt ạ 🧳 "
                f"{_cap(address)} đang tìm vali, balo hay túi xách, để đi đâu ạ?")
    if state.topic:
        what = {"vali": "vali", "balo": "balo", "tui": "túi", "phukien": "phụ kiện"}.get(state.topic, "sản phẩm")
        return f"Dạ em đây ạ. {_cap(address)} muốn xem tiếp {what} hay cần em hỗ trợ gì khác ạ?"
    return f"Dạ em đây ạ, {address} cần em hỗ trợ gì ạ?"


def identity_text(address: str, question: str, facts: ShopFacts) -> str:
    if facts.creator and ASKS_CREATOR.search(fold(question)):
        return (f"Dạ V-Cute được tạo ra và quản lý bởi {facts.creator} ạ. Em là trợ lý tư vấn của shop Vali giá tốt, "
                f"{address} cần chọn vali, balo hay túi thì cứ hỏi em nha.")
    return (f"Dạ em là V-Cute, trợ lý tư vấn tự động của shop Vali giá tốt – shop bán vali, balo, túi chính hãng "
            f"Hùng Phát ạ. Em giúp {address} chọn mẫu hợp nhu cầu; báo giá, gửi ảnh, chốt đơn thì nhân viên shop hỗ trợ ạ.")


def capability_text(address: str) -> str:
    return (f"Dạ em có thể tư vấn {address} chọn vali, balo, túi theo nhu cầu (đi mấy ngày, xách tay hay ký gửi, "
            "ưu tiên nhẹ hay bền), so sánh các mẫu và chất liệu, và trả lời thông tin shop như địa chỉ, giao hàng, "
            f"bảo hành. Báo giá, gửi ảnh và chốt đơn thì nhân viên shop hỗ trợ ạ. {_cap(address)} đang cần tìm gì ạ?")


def thanks_text(address: str) -> str:
    return f"Dạ không có gì ạ, {address} cần thêm gì cứ nhắn em nha 😊"


def bye_text(address: str) -> str:
    return f"Dạ em cảm ơn {address} đã ghé shop ạ, cần gì cứ nhắn em nha. Chúc {address} một ngày vui!"


# -- clarifying questions -----------------------------------------------------------------------------------------
def missing_slot(state: ConversationState, intent: str) -> str:
    """The one key slot to ask about, or ''. Vali: trip length / size first, then (advice only) the priority."""
    p = state.profile
    topic = state.topic
    if not topic:
        return "topic" if not (p.get("purpose") or p.get("trip_days") or p.get("user")) else ""
    if topic == "vali":
        if p.get("size") is None and p.get("trip_days") is None and not p.get("carry"):
            return "trip"  # "size nhỏ" sets carry (xách tay)
        if intent == "need_advice" and not p.get("priorities"):
            return "priority"
        return ""
    if topic in ("balo", "tui") and not (p.get("purpose") or p.get("features")):
        return "purpose"
    return ""


def clarify_question(slot: str, address: str, topic: str) -> str:
    a = _cap(address)
    return {
        "topic": f"{a} đang tìm vali, balo hay túi xách ạ?",
        "trip": f"{a} định đi mấy ngày, hay cần vali xách tay lên máy bay ạ?",
        "priority": f"{a} ưu tiên vali nhẹ, bền chống va đập hay giá mềm ạ?",
        "purpose": (f"{a} dùng {'balo' if topic == 'balo' else 'túi'} để đi học, đi làm hay đi du lịch ạ?"),
    }.get(slot, "")


def assumption_for(slot: str, topic: str) -> str:
    return {
        "trip": "chưa biết khách đi mấy ngày: tạm chọn size 20 inch (xách tay, đi 2-3 ngày) và nói rõ là đang tạm chọn",
        "priority": "chưa biết khách ưu tiên gì: chọn mẫu cân bằng nhẹ và bền, nói rõ lý do",
        "purpose": "chưa biết khách dùng vào việc gì: chọn mẫu dùng được nhiều việc, nói rõ",
        "topic": "",
    }.get(slot, "")


def budget_cap(state: ConversationState) -> str:
    budget = state.profile.get("budget_max")
    if not budget:
        return ""
    if budget <= LOW_BUDGET:
        return "low"
    if budget <= MID_BUDGET:
        return "mid"
    return ""


def apply_budget(products: Sequence[Any], cap: str) -> tuple[list[Any], bool]:
    """Drop premium lines (aluminium frame / body) for a low budget; keep them if nothing else is left.
    Returns (products, dropped_any)."""
    if not cap:
        return list(products), False

    def premium(p: Any) -> bool:
        materials = set(p.metadata.get("materials") or ())
        if cap == "mid":
            return "nhom nguyen khoi" in fold(p.name)
        return bool(materials & PREMIUM) or "khung nhom" in fold(p.name) or "nhom nguyen khoi" in fold(p.name)

    kept = [p for p in products if not premium(p)]
    if not kept:
        return list(products), False
    return kept, len(kept) < len(products)


def adults_first(products: Sequence[Any], state: ConversationState) -> list[Any]:
    """Kids' suitcases last unless the customer shops for a child (live replay: "Vali size nhỏ" → Vali trẻ em)."""
    if state.profile.get("user") == "tre em":
        return list(products)
    return sorted(products, key=lambda p: bool(re.search(r"\btre em\b", fold(p.name))))


def priorities_first(products: Sequence[Any], state: ConversationState) -> list[Any]:
    """Stable rerank by the customer's stated priority. "sợ vỡ" → PC / ABS + PC / aluminium first, fabric last
    (live check: a worry about breaking still got the fabric suitcase first)."""
    if not {"chong vo", "ben"} & set(state.profile.get("priorities") or ()):
        return list(products)  # "bền nhất" ranks the same way: PC / aluminium before fabric

    def rank(p: Any) -> int:
        materials = set(p.metadata.get("materials") or ())
        if materials & {"pc", "nhom"}:
            return 0
        if materials & {"pp"}:
            return 1
        if "vai" in materials:
            return 3
        return 2

    return sorted(products, key=rank)


_MORE = re.compile(r"\b(?:them|khac|nua)\b")


def new_first(products: Sequence[Any], state: ConversationState, question: str) -> list[Any]:
    """"xem thêm vài mẫu", "mẫu khác": products already shown go last (live check: "xem thêm" showed the same
    suitcase again)."""
    if not state.shown or not _MORE.search(fold(question)):
        return list(products)
    shown = set(state.shown)
    return sorted(products, key=lambda p: bool(shown & {p.id, *getattr(p, "product_ids", ())}))


def widen_for_complete(plan: Plan, result: Any, parsed: Any) -> None:
    """"Balo nào dưới 400k?" and the catalog has exactly 2: show both (the customer asked by a filter, the answer
    is short and complete). Only for a search whose filters came from this message."""
    n = len(getattr(result, "products", ()) or ())
    if (plan.products != "search" or not getattr(result, "complete", False) or not getattr(result, "filtered", False)
            or not 1 < n <= 3 or plan.clarify):
        return
    if parsed is None or not (parsed.price_max or parsed.price_min or parsed.colors or parsed.features):
        return
    plan.max_products, plan.show_all = max(plan.max_products, n), True
    plan.instructions.append(f"Kết quả tra cứu đầy đủ chỉ có {n} mẫu đúng yêu cầu: giới thiệu đủ {n} mẫu này.")


# -- the policy ---------------------------------------------------------------------------------------------------
_NO_PRODUCTS = {"smalltalk", "shop_info", "complaint", "out_of_scope", "discount", "handoff"}
_CLOSING = ("Chỉ hỏi lại khách khi câu hỏi giúp chọn được mẫu; không lặp lại câu hỏi kết của tin trước, "
            "không dùng câu \"Anh/chị cần size nào ạ?\" làm câu kết mặc định.")
_NO_GREETING = "Không chào lại (không \"Dạ em chào\", \"Xin chào\"), không tự giới thiệu tên; vào thẳng câu trả lời."
_TOPIC_KNOWLEDGE = {"vali": ["materials", "sizes", "anti_break", "tsa"], "balo": ["care"], "tui": ["care"]}


BUDGET_NOTE = ("Ngân sách của khách thấp (khoảng {budget} trở xuống): không đề xuất vali khung nhôm hay nhôm nguyên "
               "khối (dòng cao cấp, thường vượt ngân sách); ưu tiên vali nhựa ABS, PP, ABS + PC hoặc vali vải và nói lý do.")


def decide(u: Understanding, state: ConversationState, turn: TurnUpdate, *, address: str, question: str,
           facts: ShopFacts, has_referents: bool) -> Plan:
    plan = _decide(u, state, turn, address=address, question=question, facts=facts, has_referents=has_referents)
    if plan.budget_cap == "low" and not plan.template and plan.intent not in ("shop_info", "discount"):
        from app.data.attributes import format_price

        plan.instructions.append(BUDGET_NOTE.format(budget=format_price(state.profile.get("budget_max"))))
    return plan


def _decide(u: Understanding, state: ConversationState, turn: TurnUpdate, *, address: str, question: str,
            facts: ShopFacts, has_referents: bool) -> Plan:
    intent = u.intent
    first = state.first_turn_of_session
    greet_line = ("Đây là lượt đầu của cuộc trò chuyện: mở đầu bằng một câu chào ngắn và giới thiệu em là V-Cute, "
                  "trợ lý tư vấn của shop Vali giá tốt." if first else _NO_GREETING)

    if intent == "greeting":
        return Plan(intent, template=greeting_text(address, state))
    if intent == "identity":
        return Plan(intent, template=identity_text(address, question, facts))
    if intent == "capability":
        return Plan(intent, template=capability_text(address))
    if intent == "thanks":
        return Plan(intent, template=thanks_text(address))
    if intent == "bye":
        return Plan(intent, template=bye_text(address))

    plan = Plan(intent, greet=first, budget_cap=budget_cap(state))
    lines = plan.instructions
    lines.append(greet_line)

    if intent in _NO_PRODUCTS or (intent == "confused" and not state.shown):
        if intent == "shop_info":
            lines.append("Trả lời đúng câu khách hỏi về shop, chỉ dựa vào THÔNG TIN CỬA HÀNG; mục ghi \"(chưa có)\" "
                         "thì nói em chưa có thông tin và mời nhắn \"gặp nhân viên\". Không giới thiệu sản phẩm.")
            if u.topic == "wholesale":
                plan.handoff_offer = True
                lines.append("Shop có bán sỉ: mời khách nhắn \"gặp nhân viên\" để nhân viên báo giá sỉ.")
        elif intent == "discount":
            plan.handoff_offer = True
            lines.append("Em chưa có thông tin khuyến mãi, không hứa giảm giá; mời khách nhắn \"gặp nhân viên\" để "
                         "nhân viên báo giá cụ thể. Không giới thiệu sản phẩm.")
        elif intent == "complaint":
            lines.append("Khách chưa hài lòng với câu trả lời trước: xin lỗi ngắn gọn, nói lại em hiểu khách đang "
                         "cần gì (theo NHU CẦU KHÁCH ĐÃ NÓI và tin nhắn trước), rồi hỏi đúng một câu để làm rõ. "
                         "Không liệt kê sản phẩm.")
        elif intent == "out_of_scope":
            lines.append("Câu hỏi ngoài phạm vi: trả lời nhẹ nhàng là em chỉ tư vấn vali, balo, túi của shop, "
                         "hỏi khách có cần tìm gì không. Không liệt kê sản phẩm.")
        elif intent == "confused":
            lines.append("Khách còn phân vân: trấn an ngắn, gợi ý một cách chọn đơn giản và hỏi đúng một câu.")
        else:  # smalltalk
            lines.append("Đáp lại thân thiện, ngắn (1-2 câu); nếu hợp thì hỏi khách cần tìm gì. Không liệt kê sản phẩm.")
        return plan

    lines.append(_CLOSING)

    if intent == "confused":  # with products shown: help choose among them
        plan.products, plan.max_products, plan.candidates = "shown", 1, 3
        lines.append("Khách chưa quyết (ví dụ chưa biết chọn màu/mẫu nào): gợi ý nhẹ một lựa chọn trong các sản phẩm "
                     "vừa gửi kèm lý do ngắn, rồi hỏi đúng một câu. Không gửi danh sách mới.")
        return plan

    if intent == "product_detail":
        plan.products = "referred" if has_referents else "shown"
        plan.max_products, plan.candidates = 3, 3
        lines.append("Trả lời đúng điều khách hỏi về sản phẩm đang nói tới (theo danh sách bên dưới), ngắn gọn. "
                     "Không giới thiệu thêm mẫu khác.")
        return plan

    if intent in ("price", "photo", "order"):
        plan.products = "referred" if has_referents else ("shown" if state.shown or state.focus else "search")
        plan.max_products, plan.candidates, plan.handoff_offer = 1, 2, True
        if intent == "price":
            lines.append("Nêu giá nếu danh sách có giá; nếu ghi \"liên hệ\" thì nói shop chưa niêm yết giá mẫu đó và mời "
                         "nhắn \"gặp nhân viên\" để nhân viên báo giá. Nhắc đúng tên mẫu khách đang hỏi.")
        elif intent == "photo":
            lines.append("Em chưa gửi ảnh được: gửi link sản phẩm (nếu có trong danh sách) để khách xem ảnh, hoặc mời "
                         "nhắn \"gặp nhân viên\" để nhân viên gửi ảnh.")
        else:
            lines.append("Khách muốn đặt hàng: xác nhận lại mẫu và size khách chọn (nếu đã rõ), nói nhân viên sẽ "
                         "xác nhận và chốt đơn; khách có thể để lại số điện thoại và địa chỉ (không bắt buộc). "
                         "Không tự nhận là đã đặt hay đã giữ hàng.")
        return plan

    if intent in ("knowledge", "compare"):
        plan.knowledge = list(_TOPIC_KNOWLEDGE.get(state.topic or "vali", []))
        if intent == "compare" and has_referents:
            plan.products, plan.max_products, plan.candidates = "referred", 3, 3
            lines.append("So sánh đúng các mẫu khách nhắc, theo đúng thông số trong danh sách; kết luận mẫu nào hợp "
                         "với ai.")
        else:
            examples = 3 if u.asks_list else 2
            # a comparison needs both sides in the facts (P0.6-3 comparison facts come from the candidates)
            plan.products, plan.max_products = "search", examples
            plan.candidates = 4 if intent == "compare" else examples
            lines.append("Trả lời câu hỏi của khách TRƯỚC (kiến thức chung, giải thích ngắn gọn có lý do), sau đó "
                         f"mới nêu tối đa {examples} mẫu làm ví dụ nếu thật sự liên quan; không cần thì không nêu mẫu.")
        return plan

    # need_advice / product_search
    slot = missing_slot(state, intent)
    bare_search = intent == "product_search" and not u.asks_list and not has_referents and _bare(turn)
    if slot and (intent == "need_advice" or bare_search) and state.clarify_count < MAX_CLARIFY:
        plan.clarify = slot
        question_text = clarify_question(slot, address, state.topic)
        plan.clarify_text = question_text
        lines.append("Chưa đủ thông tin để chọn mẫu: nếu khách vừa nói điều gì (lo vỡ, cho ai, đi đâu) thì đáp lại "
                     f"một câu ngắn, rồi hỏi ĐÚNG MỘT câu: \"{question_text}\" Không giới thiệu sản phẩm.")
        return plan
    if slot and state.clarify_count >= MAX_CLARIFY:
        plan.assumption = assumption_for(slot, state.topic)
    # need_advice states a new need ("sợ nó bị vỡ"): search again with it, even if "nó" points at the last product
    plan.products = "referred" if has_referents and intent == "product_search" else "search"
    if u.asks_list:
        plan.max_products, plan.candidates = 3, 3
        lines.append("Khách muốn xem các lựa chọn: nêu tối đa 3 mẫu khác nhau rõ rệt, mỗi mẫu một dòng với điểm "
                     "khác biệt chính.")
    else:
        plan.max_products, plan.candidates = 2, 3
        lines.append("Giới thiệu 1 mẫu chính hợp nhất với nhu cầu của khách, kèm lý do gắn với nhu cầu đó (đi mấy "
                     "ngày, ưu tiên gì, cho ai); có thể thêm 1 mẫu thay thế dạng \"nếu anh/chị ưu tiên ... thì ...\". "
                     "Không liệt kê nhiều mẫu.")
    if plan.assumption:
        lines.append(f"Giả định: {plan.assumption}.")
    return plan


def _bare(turn: TurnUpdate) -> bool:
    """A search that names only the category ("vali", "có vali không"): nothing to choose by yet."""
    c = turn.constraints
    return not (c.material or c.size_inch is not None or c.size_cmp or c.features or c.colors or c.price_max
                or c.price_min or c.sort or c.trip_sizes)


# -- deterministic clean-up of the reply ----------------------------------------------------------------------
_REGREETING = re.compile(r"^\s*(?:dạ,?\s*)?(?:em\s+)?(?:xin\s+)?chào\s+(?:anh/chị|anh|chị|bạn)(?:\s+ạ)?\s*[,!.]?\s*",
                         re.IGNORECASE)
_INTRO = re.compile(r"^\s*(?:dạ,?\s*)?em là v-?cute[^.!?\n]*[.!?]\s*", re.IGNORECASE)


def strip_regreeting(text: str) -> str:
    """Not the first turn: drop an opening "Dạ em chào anh/chị," / "Em là V-Cute, ..." the model added anyway."""
    out = _REGREETING.sub("", text, count=1)
    out = _INTRO.sub("", out, count=1)
    if out != text and out:
        out = out[:1].upper() + out[1:]
        if not out.lower().startswith("dạ"):
            out = "Dạ " + out[:1].lower() + out[1:]
    return out or text


_LAST_QUESTION = re.compile(r"([^.!?\n]*\?)[\s\W]*$")


def closing_question(text: str) -> str:
    m = _LAST_QUESTION.search(text or "")
    return re.sub(r"[^\w ]", "", fold(m.group(1))).strip() if m else ""


def vary_closing(text: str, previous_bot: Optional[str]) -> str:
    """Drop the closing question when it repeats the previous answer's closing question word for word (Phase F:
    "Anh/chị cần size nào ạ? 😊" every turn)."""
    if not previous_bot:
        return text
    last = closing_question(text)
    if not last or last != closing_question(previous_bot):
        return text
    m = _LAST_QUESTION.search(text)
    trimmed = text[: m.start(1)].rstrip(" \n,")
    return trimmed if len(trimmed.split()) >= 4 else text


_PREMIUM_PICK = re.compile(r"\b(?:khung nhom|nhom nguyen khoi)\b")
_PREMIUM_NEGATED = re.compile(r"\b(?:khong nen|tranh|vuot|cao cap hon|dat hon|khong hop|thuong vuot|khong phu hop)\b")


def premium_advice(text: str, cap: str) -> bool:
    """A low-budget answer that still recommends an aluminium suitcase (live replay: "ngân sách 1 triệu → khung
    nhôm"). A sentence that warns against it ("khung nhôm thường vượt ngân sách") is fine."""
    if cap != "low":
        return False
    for sentence in re.split(r"(?<=[.!?\n])", text or ""):
        f = fold(sentence)
        if _PREMIUM_PICK.search(f) and not _PREMIUM_NEGATED.search(f):
            return True
    return False
