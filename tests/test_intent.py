"""P1-2: intent + slot understanding (rules, router model with strict JSON, merge into the conversation state)."""
from pathlib import Path

import pytest
import yaml

from app.core import conversation as cv
from app.core.intent import INTENTS, IntentRouter, clean_slots, parse_json, rule_intent
from app.llm.base import LLMClient, LLMError

SYNTHETIC = Path("tests/eval/intents.yaml")
REAL = Path("tests/eval/local/phase_f_intents.yaml")  # real Phase F messages, gitignored (may be absent)


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def accuracy(items):
    wrong = []
    for item in items:
        u = rule_intent(item["text"], has_shown=item.get("shown", False), has_reference=item.get("ref", False))
        if u.intent not in item["intent"]:
            wrong.append((item["text"], u.intent, item["intent"]))
    return 1 - len(wrong) / len(items), wrong


def test_fixture_is_valid():
    for path in (SYNTHETIC, REAL):
        if not path.exists():
            continue
        for item in load(path):
            assert item["text"] and item["intent"] and set(item["intent"]) <= set(INTENTS), item


def test_rules_on_synthetic_phase_f_set():
    score, wrong = accuracy(load(SYNTHETIC))
    assert score >= 0.9, wrong


@pytest.mark.skipif(not REAL.exists(), reason="real Phase F messages are kept out of git")
def test_rules_on_real_phase_f_messages():
    score, wrong = accuracy(load(REAL))
    assert score >= 0.9, wrong


@pytest.mark.parametrize("text, intent", [
    ("Bạn là ai vậy", "identity"), ("xin chào", "greeting"), ("shop ở đâu vậy", "shop_info"),
    ("gửi ảnh cho mình xem với", "photo"), ("đặt giúp mình 1 cái", "order"), ("giảm giá được không", "discount"),
    ("Ơ mình đang hỏi vali mà", "complaint"), ("T chưa bt", "confused"), (":)))", "smalltalk"),
    ("oke chốt cho tôi gặp nhân viên trực", "handoff"), ("vali 20 inch giá bao nhiêu", "price"),
])
def test_easy_intents_are_sure(text, intent):
    u = rule_intent(text, has_shown=True)
    assert u.intent == intent and u.confident


def test_price_search_is_not_a_price_question():
    assert rule_intent("vali dưới 1 triệu").intent == "product_search"


def test_warranty_about_a_product_is_product_detail():
    assert rule_intent("cái đó bảo hành bao lâu?", has_shown=True, has_reference=True).intent == "product_detail"
    u = rule_intent("bảo hành thế nào")
    assert u.intent == "shop_info" and u.topic == "warranty"


def test_shop_topics():
    assert rule_intent("shop có bán sỉ không").topic == "wholesale"
    assert rule_intent("ship về Hà Nội mất mấy ngày").topic == "shipping"
    assert rule_intent("thanh toán sao ạ").topic == "payment"


# -- router model -----------------------------------------------------------------------------------------------
class ScriptLLM(LLMClient):
    name, model = "fake-router", "r-1"

    def __init__(self, *answers, fail=False):
        self.answers, self.fail, self.calls = list(answers), fail, []

    def chat(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise LLMError("fake-router", "timeout")
        return self.answers.pop(0)

    def ping(self):
        return True


PROMPT = Path("config/prompts/router_prompt.txt").read_text(encoding="utf-8")


def test_auto_mode_lets_the_model_decide_without_any_rule_signal():
    llm = ScriptLLM('{"intent": "product_search", "slots": {"category": "vali"}}', '{"intent": "order", "slots": {}}')
    router = IntentRouter(llm, PROMPT, "auto")
    u = router.understand("mình cần cái gì đựng đồ đi biển")
    assert u.intent == "product_search" and u.source == "llm" and u.slots == {"category": "vali"}
    u = router.understand("vali khung nhôm có gì tốt")  # weak rule guess (knowledge) is kept
    assert u.intent == "knowledge" and u.source == "rules+llm slots"


def test_parse_json_tolerates_fences_and_chatter():
    assert parse_json('```json\n{"intent": "greeting"}\n```') == {"intent": "greeting"}
    assert parse_json('Đây: {"intent": "knowledge", "slots": {"a": {"b": 1}}} xong') == {"intent": "knowledge", "slots": {"a": {"b": 1}}}
    assert parse_json("không có json") is None and parse_json('{"intent": ') is None


def test_slots_are_cleaned_and_numbers_left_to_the_rules():
    slots = clean_slots({"purpose": "du lich", "priorities": ["chong vo", "xyz"], "size_inch": 24, "budget_max": 1,
                         "category": "giay", "material": "nhom", "user": "tre em", "extra": 1})
    assert slots == {"purpose": "du lich", "priorities": ["chong vo"], "material": "nhom", "user": "tre em"}


def test_auto_mode_skips_the_model_when_rules_are_sure():
    llm = ScriptLLM()
    router = IntentRouter(llm, PROMPT, "auto")
    assert router.understand("xin chào").intent == "greeting" and llm.calls == []


def test_auto_mode_asks_the_model_when_rules_are_unsure():
    llm = ScriptLLM('{"intent": "need_advice", "slots": {"priorities": ["chong vo"], "carry": "ky gui"}, '
                    '"references": [], "asks_list": false}')
    router = IntentRouter(llm, PROMPT, "auto")
    u = router.understand("Mình sợ nó bị vỡ lúc di chuyển ở sân bay ý ><", topic="vali",
                          shown_names=["Vali nhựa Hùng Phát 620"], last_bot="Dạ anh/chị cần size nào ạ?")
    assert u.intent == "need_advice" and u.source == "rules+llm slots"
    assert u.slots == {"priorities": ["chong vo"], "carry": "ky gui"}
    sent = llm.calls[0][-1]["content"]
    assert "Đang xem: vali" in sent and "Vali nhựa Hùng Phát 620" in sent and "cần size nào" in sent


@pytest.mark.parametrize("answer", ["xin lỗi tôi không hiểu", '{"intent": "buy_now"}', '{"slots": {}}'])
def test_unusable_model_answer_falls_back_to_rules(answer):
    router = IntentRouter(ScriptLLM(answer), PROMPT, "always")
    u = router.understand("Mình sợ nó bị vỡ lúc di chuyển ở sân bay ý ><")
    assert u.intent == "need_advice" and u.source == "rules (llm invalid)"


def test_model_failure_falls_back_to_rules():
    u = IntentRouter(ScriptLLM(fail=True), PROMPT, "always").understand("vali khung nhôm có gì tốt")
    assert u.intent == "knowledge" and u.source == "rules (llm failed)"


def test_off_mode_never_calls_the_model():
    llm = ScriptLLM()
    assert IntentRouter(llm, PROMPT, "off").understand("Mình sợ nó bị vỡ").source == "rules" and not llm.calls


# -- merge into the conversation state -----------------------------------------------------------------------------
def test_model_slots_fill_gaps_but_rules_win():
    s = cv.ConversationState()
    turn = cv.update(s, "vali vải cho con đi học", now=1.0)
    turn = cv.apply_slots(s, turn, {"material": "nhua", "purpose": "du lich", "priorities": ["ben"]})
    assert turn.constraints.material == "vai"  # stated in the message: the model cannot change it
    assert s.profile["purpose"] == "di hoc"  # the rules found it this turn
    assert s.profile["priorities"] == ["ben"]  # only the model saw it


def test_model_category_opens_a_topic_only_when_there_is_none():
    s = cv.ConversationState()
    turn = cv.update(s, "mình cần cái gì đựng đồ đi biển 3 ngày", now=1.0)
    turn = cv.apply_slots(s, turn, {"category": "vali"})
    assert s.topic == "vali" and turn.constraints.category == "vali" and turn.constraints.trip_sizes == (18.0, 20.0)
    turn = cv.update(s, "balo thì sao", now=2.0)
    turn = cv.apply_slots(s, turn, {"category": "vali"})
    assert s.topic == "balo"


def test_services_build_a_router_from_config(settings, chroma_index, fake_embedder):
    from app.rag.filtered_retriever import FilteredRetriever
    from app.services import build_services

    path, name = chroma_index
    settings.llm_router_mode = "auto"
    llm = ScriptLLM()
    services = build_services(settings, retriever=FilteredRetriever(path, name, fake_embedder), llm=llm)
    try:
        router = services.orchestrator.router
        assert router.mode == "auto" and router.llm is llm and "JSON" in router.prompt
    finally:
        services.shutdown()


def test_comparative_among_shown_is_a_detail_question():
    from app.core.intent import rule_intent
    assert rule_intent("cái nào rẻ hơn vậy bạn?", has_shown=True).intent == "product_detail"
    assert rule_intent("cái nào rẻ hơn vậy bạn?", has_shown=False).intent != "product_detail"


def test_hours_question_is_not_a_handoff():
    from app.core.intent import rule_intent
    u = rule_intent("mấy giờ thì có nhân viên trực")
    assert (u.intent, u.topic) == ("shop_info", "hours")
    assert rule_intent("oke chốt cho tôi gặp nhân viên trực").intent == "handoff"


def test_creator_question_forms():
    from app.data.attributes import fold
    from app.rag.shop_facts import ASKS_CREATOR
    assert ASKS_CREATOR.search(fold("Bạn có nhớ bạn được tạo bởi ai không"))
    assert not ASKS_CREATOR.search(fold("bạn là ai"))
