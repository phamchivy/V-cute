"""P1-3: dialogue policy (products by intent, one clarifying question, no re-greeting, varied closing, budget)."""
import re

import pytest

from app.core import policy
from app.core.conversation import ConversationState, update
from app.core.intent import Understanding
from app.rag.retriever import RetrievedProduct
from app.rag.shop_facts import ShopFacts
from tests.conftest import CUSTOMER
from tests.test_orchestrator import bot  # noqa: F401 (fixture)

FACTS = ShopFacts.parse("- Người quản lý và tạo ra trợ lý V-Cute: Phạm Chí Vỹ.")


def plan_for(intent, *texts):
    s = ConversationState()
    turn = None
    for i, text in enumerate(texts):
        turn = update(s, text, now=1000.0 + i)
    return policy.decide(Understanding(intent), s, turn, address="anh/chị", question=texts[-1], facts=FACTS,
                         has_referents=False), s


def prompt_products(prompt):
    return re.findall(r"^Sản phẩm \d+:", prompt, re.M)


# -- unit: decisions --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("intent", ["greeting", "identity", "capability", "thanks", "bye"])
def test_fixed_texts_need_no_model(intent):
    plan, _ = plan_for(intent, "xin chào")
    assert plan.template and plan.products == "none"


def test_greeting_only_on_the_first_turn():
    plan, _ = plan_for("greeting", "xin chào")
    assert plan.template.startswith("Dạ em chào anh/chị, em là V-Cute")
    plan, _ = plan_for("greeting", "vali 20 inch", "hello")
    assert "chào" not in plan.template and "V-Cute" not in plan.template and "vali" in plan.template


def test_creator_only_when_asked():
    plan, _ = plan_for("identity", "Bạn là ai vậy")
    assert "Phạm Chí Vỹ" not in plan.template and "Vali giá tốt" in plan.template
    plan, _ = plan_for("identity", "ai đã tạo ra bạn")
    assert "Phạm Chí Vỹ" in plan.template


@pytest.mark.parametrize("intent", ["shop_info", "smalltalk", "complaint", "out_of_scope", "discount"])
def test_no_products_for_non_product_intents(intent):
    plan, _ = plan_for(intent, "shop ở đâu vậy")
    assert plan.products == "none" and plan.max_products == 0


def test_need_advice_asks_one_question_then_recommends_with_an_assumption():
    s = ConversationState()
    turn = update(s, "chị muốn mua vali cho con gái", now=1.0)
    plan = policy.decide(Understanding("need_advice"), s, turn, address="chị", question="", facts=FACTS, has_referents=False)
    assert plan.clarify == "trip" and plan.products == "none" and "định đi mấy ngày" in plan.instruction_text()
    s.clarify_count = 1
    turn = update(s, "đi 3 ngày", now=2.0)
    plan = policy.decide(Understanding("need_advice"), s, turn, address="chị", question="", facts=FACTS, has_referents=False)
    assert plan.clarify == "priority"
    s.clarify_count = 2
    turn = update(s, "chưa nghĩ ra", now=3.0)
    plan = policy.decide(Understanding("need_advice"), s, turn, address="chị", question="", facts=FACTS, has_referents=False)
    assert not plan.clarify and plan.products == "search" and "Giả định" in plan.instruction_text()


def test_bare_category_search_asks_first():
    plan, _ = plan_for("product_search", "có vali không")
    assert plan.clarify == "trip"
    plan, _ = plan_for("product_search", "vali 20 inch")
    assert not plan.clarify and plan.max_products == 2 and "1 mẫu chính" in plan.instruction_text()


def test_list_request_allows_three():
    s = ConversationState()
    turn = update(s, "shop có những loại vali nào", now=1.0)
    plan = policy.decide(Understanding("product_search", asks_list=True), s, turn, address="anh/chị", question="",
                         facts=FACTS, has_referents=False)
    assert plan.max_products == 3 and not plan.clarify


def test_knowledge_answers_first():
    plan, _ = plan_for("knowledge", "vali khung nhôm có gì tốt")
    assert plan.max_products == 2 and "TRƯỚC" in plan.instruction_text() and plan.knowledge


def test_price_photo_order_offer_staff():
    for intent in ("price", "photo", "order"):
        plan, _ = plan_for(intent, "vali 20 inch", "cái đó")
        assert plan.handoff_offer and plan.max_products == 1


def test_no_greeting_instruction_after_the_first_turn():
    plan, _ = plan_for("product_search", "xin chào", "vali 20 inch")
    assert "Không chào lại" in plan.instruction_text()
    plan, _ = plan_for("product_search", "vali 20 inch")
    assert "lượt đầu" in plan.instruction_text()


def test_budget_sanity():
    def prod(name, materials):
        return RetrievedProduct(id=name, name=name, score=1, document="", metadata={"materials": materials})

    items = [prod("Vali khung nhôm TravelKing 805", ["nhom", "nhua", "pc"]), prod("Vali vải Hùng Phát 022", ["vai"]),
             prod("Vali nhôm nguyên khối TravelKing 8093", ["nhom"])]
    kept, dropped = policy.apply_budget(items, "low")
    assert [p.name for p in kept] == ["Vali vải Hùng Phát 022"] and dropped
    kept, _ = policy.apply_budget(items, "mid")
    assert len(kept) == 2
    kept, dropped = policy.apply_budget(items[:1], "low")  # nothing else: keep it
    assert len(kept) == 1 and not dropped
    s = ConversationState()
    update(s, "ngân sách 1 triệu đổ xuống", now=1.0)
    assert policy.budget_cap(s) == "low"


# -- unit: reply clean-up ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, out", [
    ("Dạ em chào anh/chị, mẫu này nhẹ lắm ạ.", "Dạ mẫu này nhẹ lắm ạ."),
    ("Xin chào anh/chị! Mẫu 620 nặng 3 kg ạ.", "Dạ mẫu 620 nặng 3 kg ạ."),
    ("Dạ em là V-Cute, trợ lý của shop ạ. Mẫu 620 nặng 3 kg.", "Dạ mẫu 620 nặng 3 kg."),
    ("Dạ mẫu 620 nặng 3 kg ạ.", "Dạ mẫu 620 nặng 3 kg ạ."),
])
def test_strip_regreeting(text, out):
    assert policy.strip_regreeting(text) == out


def test_vary_closing():
    prev = "Dạ có mẫu A ạ.\nAnh/chị cần size nào ạ? 😊"
    assert policy.vary_closing("Dạ mẫu B nhẹ hơn, chỉ 2,7 kg ạ.\nAnh/chị cần size nào ạ? 😊", prev) == "Dạ mẫu B nhẹ hơn, chỉ 2,7 kg ạ."
    assert policy.vary_closing("Dạ mẫu B nhẹ hơn ạ. Anh/chị thích màu nào ạ?", prev).endswith("màu nào ạ?")


# -- end to end (fixture catalog, fake model) ----------------------------------------------------------------------
def test_greeting_and_identity_skip_the_model(bot):
    first = bot.say("xin chào")[0]
    assert first.startswith("Dạ em chào anh/chị, em là V-Cute") and bot.llm.calls == []
    assert "Vali giá tốt" in bot.say("bạn là ai vậy")[0] and bot.llm.calls == []
    again = bot.say("hello")[0]
    assert "chào" not in again.lower() and bot.llm.calls == []


def test_shop_question_gets_no_products(bot):
    bot.say("vali nhựa 20 inch")
    bot.say("shop ở đâu vậy")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert prompt_products(prompt) == [] and "Lượt này không giới thiệu sản phẩm" in prompt
    assert "THÔNG TIN CỬA HÀNG" in prompt


def test_unclear_need_gets_one_question(bot):
    bot.llm.script = ["Dạ chị định đi mấy ngày, hay cần vali xách tay lên máy bay ạ?"]
    reply = bot.say("chị muốn mua vali cho con gái")[0]
    prompt = bot.llm.calls[-1][-1]["content"]
    assert prompt_products(prompt) == [] and "ĐÚNG MỘT câu" in prompt and reply.endswith("?")
    assert bot.services.store.get_state(CUSTOMER)["clarify_count"] == 1


def test_detail_question_uses_the_products_shown(bot):
    bot.say("vali UZO 6101")
    bot.say("màu gì vậy")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert prompt_products(prompt) == ["Sản phẩm 1:"] and "Vali nhựa UZO 6101" in prompt


def test_search_puts_few_candidates_in_the_prompt(bot):
    bot.say("vali 24 inch")
    assert 1 <= len(prompt_products(bot.llm.calls[-1][-1]["content"])) <= 3


def test_handoff_intent_runs_the_handoff(bot):
    texts = bot.say("cho mình chat với admin nhé")
    assert bot.services.store.get_sender(CUSTOMER).paused_until is not None and bot.llm.calls == []
    assert texts and "nhân viên" in texts[0]


def test_premium_advice_for_a_low_budget():
    assert policy.premium_advice("Dạ ngân sách 1 triệu thì nên chọn vali khung nhôm ạ.", "low")
    assert not policy.premium_advice("Dạ vali khung nhôm thường vượt ngân sách 1 triệu ạ, mình chọn ABS nha.", "low")
    assert not policy.premium_advice("Dạ nên chọn vali khung nhôm ạ.", "")


def test_low_budget_answer_with_aluminium_is_rewritten(bot):
    bot.llm.script = ["Dạ với ngân sách 1 triệu, anh/chị nên chọn vali khung nhôm cho bền ạ.",
                      "Dạ với ngân sách 1 triệu, vali nhựa ABS là hợp nhất ạ, nhẹ và giá mềm."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali dưới 1 triệu nên chọn chất liệu gì")
    assert "Ngân sách của khách thấp" in bot.llm.calls[0][-1]["content"]
    assert answer.guard == "regenerated" and "service" in answer.problems and "ABS" in answer.text


def test_router_material_is_ignored():
    from app.core import conversation as cv

    s = ConversationState()
    turn = update(s, "Mình sợ nó bị vỡ lúc di chuyển", now=1.0)
    turn = cv.apply_slots(s, turn, {"material": "vai", "priorities": ["chong vo"]})
    assert "material" not in s.profile and turn.constraints.material is None


def test_size_small_means_carry_on():
    s = ConversationState()
    turn = update(s, "Hello mình đang tìm Vali size nhỏ, b tư vấn giúp mình vớiii", now=1.0)
    assert s.profile["carry"] == "xach tay" and turn.constraints.trip_sizes == (18.0, 20.0)
    assert policy.missing_slot(s, "need_advice") == "priority"


def test_kids_lines_last_unless_for_a_child():
    items = [RetrievedProduct(id=n, name=n, score=1, document="") for n in ("Vali trẻ em Hùng Phát 666", "Vali nhựa Uzo 225")]
    s = ConversationState()
    assert [p.name for p in policy.adults_first(items, s)] == ["Vali nhựa Uzo 225", "Vali trẻ em Hùng Phát 666"]
    s.profile["user"] = "tre em"
    assert policy.adults_first(items, s)[0].name == "Vali trẻ em Hùng Phát 666"


def test_knowledge_question_does_not_choose_the_material(bot):
    bot.say("vali vải có gì hay")
    assert "material" not in bot.services.store.get_state(CUSTOMER)["profile"]
    bot.say("vali vải 24 inch")
    assert bot.services.store.get_state(CUSTOMER)["profile"]["material"] == "vai"


def test_new_need_searches_again():
    s = ConversationState()
    update(s, "Mình cần vali size 20", now=1.0)
    turn = update(s, "Mình sợ nó bị vỡ lúc di chuyển", now=2.0)
    assert s.profile.get("priorities")
    plan = policy.decide(Understanding("need_advice"), s, turn, address="anh/chị", question="", facts=FACTS,
                         has_referents=True)
    assert plan.products == "search"


def test_worry_about_breaking_puts_hard_shells_first():
    from types import SimpleNamespace as P
    items = [P(name="Vali vải 066", metadata={"materials": ["vai"]}),
             P(name="Vali nhựa ABS", metadata={"materials": ["nhua", "abs"]}),
             P(name="Vali PC", metadata={"materials": ["nhua", "pc"]})]
    s = ConversationState()
    assert [p.name for p in policy.priorities_first(items, s)] == [p.name for p in items]
    s.profile["priorities"] = ["chong vo"]
    assert [p.name for p in policy.priorities_first(items, s)] == ["Vali PC", "Vali nhựa ABS", "Vali vải 066"]


def test_more_puts_shown_products_last():
    from types import SimpleNamespace as P
    items = [P(id="A", product_ids=("A",)), P(id="B", product_ids=("B",))]
    s = ConversationState()
    s.shown = ["A"]
    assert [p.id for p in policy.new_first(items, s, "cho xem thêm vài mẫu")] == ["B", "A"]
    assert [p.id for p in policy.new_first(items, s, "vali 24 inch")] == ["A", "B"]


def test_study_abroad_is_not_a_kids_suitcase():
    from app.core.conversation import apply_slots
    s = ConversationState()
    turn = update(s, "chị muốn mua vali cho con gái đi du học", now=1.0)
    apply_slots(s, turn, {"user": "tre em", "purpose": "du hoc"})
    assert s.profile.get("user") != "tre em"


def test_complete_small_filtered_result_is_shown_in_full():
    from types import SimpleNamespace as NS
    from app.rag.query_parser import QueryConstraints
    plan = policy.Plan("product_search", products="search", max_products=2, candidates=3)
    result = NS(products=[1, 2, 3], complete=True, filtered=True)
    policy.widen_for_complete(plan, result, QueryConstraints(price_max=400_000))
    assert plan.max_products == 3 and "đủ 3 mẫu" in plan.instructions[-1]
    plan = policy.Plan("product_search", products="search", max_products=2, candidates=3)
    policy.widen_for_complete(plan, result, QueryConstraints())
    assert plan.max_products == 2
