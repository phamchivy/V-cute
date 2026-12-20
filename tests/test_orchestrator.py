"""End-to-end: signed webhook payload -> Flask -> dispatcher -> orchestrator -> (fake LLM) -> mocked Send API."""
import itertools
import json
import re

import pytest
import responses

from app.core import orchestrator as orch
from app.llm.base import Completion, LLMClient, LLMError
from app.main import create_app
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.prompt_builder import STAFF_PREFIX
from app.services import build_services
from tests.conftest import CUSTOMER, PAGE, SEND_URL, post_event

ADMIN_INBOX_APP_ID = 263902037430900
_mids = itertools.count(1)


class FakeLLM(LLMClient):
    """Answers with the first product found in the prompt, like a grounded model would."""

    name = "fake"
    model = "fake-1"

    def __init__(self):
        self.calls = []
        self.fail = False
        self.script = []  # forced answers, used first
        self.usage = None  # (prompt_tokens, completion_tokens) to report, like the GLM API does
        self.fail_attempts = 1

    def complete(self, messages):
        text = self.chat(messages)
        if self.usage is None:
            return Completion(text, model=self.model)
        return Completion(text, model="fake-1-served", prompt_tokens=self.usage[0], completion_tokens=self.usage[1])

    def chat(self, messages):
        self.calls.append(messages)
        if self.fail:
            err = LLMError("fake", "timeout")
            err.attempts = self.fail_attempts
            raise err
        if self.script:
            return self.script.pop(0)
        # the latest prompt with a product block (a guard retry ends with a correction note instead)
        user = next((m["content"] for m in reversed(messages) if m["role"] == "user" and "Tên sản phẩm" in m["content"]),
                    messages[-1]["content"])
        names = re.findall(r"Tên sản phẩm: (.+)", user)
        prices = re.findall(r"Giá: ([^;\n]+)", user)
        if not names:
            return "Dạ shop chưa có thông tin sản phẩm này ạ."
        return f"Dạ shop gợi ý **{names[0]}** giá {prices[0]} nha 😊"

    def ping(self):
        return True


def text_event(text, sender=CUSTOMER, payload=None):
    msg = {"mid": f"m_{next(_mids)}", "text": text}
    if payload:
        msg["quick_reply"] = {"payload": payload}
    return {"object": "page", "entry": [{"id": PAGE, "time": 1, "messaging": [
        {"sender": {"id": sender}, "recipient": {"id": PAGE}, "timestamp": 1, "message": msg}]}]}


def postback_event(payload, title=""):
    return {"object": "page", "entry": [{"id": PAGE, "time": 1, "messaging": [
        {"sender": {"id": CUSTOMER}, "recipient": {"id": PAGE}, "timestamp": 1,
         "postback": {"mid": f"m_{next(_mids)}", "title": title, "payload": payload}}]}]}


def echo_event(text, app_id=ADMIN_INBOX_APP_ID, metadata=None):
    msg = {"mid": f"m_{next(_mids)}", "is_echo": True, "app_id": app_id, "text": text}
    if metadata:
        msg["metadata"] = metadata
    return {"object": "page", "entry": [{"id": PAGE, "time": 1, "messaging": [
        {"sender": {"id": PAGE}, "recipient": {"id": CUSTOMER}, "timestamp": 1, "message": msg}]}]}


class Bot:
    def __init__(self, client, services, llm, rsps):
        self.client, self.services, self.llm, self.rsps = client, services, llm, rsps
        self._seen = 0

    def send(self, body):
        assert post_event(self.client, body).status_code == 200
        assert self.services.dispatcher.wait_idle(10)
        bodies = [json.loads(c.request.body) for c in self.rsps.calls]
        new = [b for b in bodies[self._seen:]]
        self._seen = len(bodies)
        return [b["message"] for b in new if "message" in b], [b["sender_action"] for b in new if "sender_action" in b]

    def say(self, text, **kw):
        messages, _ = self.send(text_event(text, **kw))
        return [m["text"] for m in messages]


@pytest.fixture
def bot(settings, chroma_index, fake_embedder):
    path, name = chroma_index
    llm = FakeLLM()
    services = build_services(settings, retriever=FilteredRetriever(path, name, fake_embedder), llm=llm)
    services.warmup()
    services.orchestrator.in_hours = lambda: True  # hand-off wording does not depend on when the tests run
    assert services.retriever.is_ready()
    app = create_app(settings, services, warmup=False)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.post(SEND_URL, json={"message_id": "mid.x"})
        yield Bot(app.test_client(), services, llm, rsps)
    services.shutdown()


def test_product_grounded_answer(bot):
    messages, actions = bot.send(text_event("Shop ơi tư vấn vali nhựa 20 inch có khóa TSA"))
    assert actions == ["typing_on"]
    (reply,) = [m["text"] for m in messages]
    assert reply.startswith("Dạ shop gợi ý Vali nhựa") and "20 inch" in reply and "đ" in reply
    assert "**" not in reply  # formatted for Messenger
    prompt = bot.llm.calls[0][-1]["content"]
    assert "Tên sản phẩm: Vali nhựa" in prompt and "Khóa TSA" in prompt
    assert bot.services.store.recent_history(CUSTOMER, 5) == [
        ("user", "Shop ơi tư vấn vali nhựa 20 inch có khóa TSA"), ("assistant", reply)]


def test_follow_up_uses_history(bot):
    first = bot.say("Mình cần balo laptop 15.6 inch")[0]
    assert "Balo laptop Marcello M602" in first
    bot.say("cái đó có màu gì?")
    msgs = bot.llm.calls[-1]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[1]["content"] == "Mình cần balo laptop 15.6 inch"
    assert msgs[2]["content"] == first
    # retrieval used the previous turn: the balo is still in the context for "cái đó"
    assert "Balo laptop Marcello M602" in msgs[3]["content"]


def test_history_limited_to_configured_turns(bot):
    for i in range(8):
        bot.say(f"vali {20 + i} inch")
    msgs = bot.llm.calls[-1]
    assert len(msgs) == 1 + 2 * bot.services.orchestrator.history_turns + 1


def test_customer_handoff_then_bot_on(bot):
    assert bot.say("Cho mình gặp nhân viên với") == [orch.HANDOFF_TEXT]
    calls_before = len(bot.llm.calls)
    assert bot.say("vali 24 inch giá bao nhiêu?") == []  # paused: staff answers
    assert len(bot.llm.calls) == calls_before
    assert bot.say("bat bot") == [orch.BOT_ON_TEXT]
    reply = bot.say("vali 24 inch giá bao nhiêu?")
    assert len(reply) == 1 and "24 inch" in reply[0]


def test_quick_reply_handoff_payload(bot):
    assert bot.say("Gặp nhân viên", payload="HANDOFF") == [orch.HANDOFF_TEXT]
    assert bot.services.store.get_sender(CUSTOMER).paused_until is not None


def test_bot_off_and_on(bot):
    assert bot.say("dừng bot") == [orch.BOT_OFF_TEXT]
    assert bot.services.store.get_sender(CUSTOMER).bot_enabled is False
    assert bot.say("balo du lịch") == []
    assert bot.say("Bật bot") == [orch.BOT_ON_TEXT]
    assert len(bot.say("balo du lịch")) == 1


def test_admin_echo_pauses_and_hash_bot_on_resumes(bot):
    messages, _ = bot.send(echo_event("Dạ em là nhân viên, em hỗ trợ chị ạ"))
    assert messages == []
    state = bot.services.store.get_sender(CUSTOMER)
    assert state.paused_until is not None
    assert bot.say("vali 28 inch") == []  # bot stays quiet while staff handles it
    bot.send(echo_event("#bot on"))
    assert bot.services.store.get_sender(CUSTOMER).paused_until is None
    assert len(bot.say("vali 28 inch")) == 1
    # staff message is part of the history the LLM sees
    assert any(m["content"] == f"{STAFF_PREFIX} Dạ em là nhân viên, em hỗ trợ chị ạ" for m in bot.llm.calls[-1])


def test_own_echo_does_not_pause(bot):
    bot.send(echo_event("Dạ shop gợi ý...", app_id=1000000000000001, metadata="vcute_bot"))
    bot.send(echo_event("Dạ shop gợi ý...", app_id=999, metadata="vcute_bot"))
    assert bot.services.store.get_sender(CUSTOMER).paused_until is None
    assert len(bot.say("túi xách nữ")) == 1


def test_llm_failure_sends_fallback(bot):
    bot.llm.fail = True
    assert bot.say("vali 20 inch") == [orch.FALLBACK_TEXT]


def test_attachment_and_postbacks(bot):
    body = text_event("x")
    del body["entry"][0]["messaging"][0]["message"]["text"]
    body["entry"][0]["messaging"][0]["message"]["attachments"] = [{"type": "image", "payload": {"url": "https://x/y.jpg"}}]
    messages, _ = bot.send(body)
    assert [m["text"] for m in messages] == [orch.ATTACHMENT_TEXT]

    messages, _ = bot.send(postback_event("GET_STARTED", "Bắt đầu"))
    assert messages[0]["text"] == orch.WELCOME_TEXT
    assert [q["payload"] for q in messages[0]["quick_replies"]][-1] == "HANDOFF"

    messages, _ = bot.send(postback_event("BALO_LAPTOP", "Balo laptop"))
    assert "Balo laptop" in messages[0]["text"]
    assert bot.llm.calls[-1][-1]["content"].count("Tư vấn giúp mình balo laptop") == 1


def test_send_failure_is_logged_not_raised(bot):
    bot.rsps.replace(responses.POST, SEND_URL, status=400, json={"error": {"message": "bad"}})
    assert len(bot.say("vali 20 inch")) == 1  # one attempt (4xx is not retried), rejected, no crash
    hist = bot.services.store.recent_history(CUSTOMER, 5)
    assert hist == [("user", "vali 20 inch")]  # undelivered answer not stored


def test_price_question_gets_every_match_and_a_complete_note(bot):
    bot.say("Có vali nào dưới 800 nghìn không?")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "TẤT CẢ sản phẩm đúng yêu cầu (vali, giá dưới 800.000đ)" in prompt
    assert "Vali nhựa PP Pika size 18 inch" in prompt and "Vali nhựa UZO 6101" in prompt and "TravelKing 301" not in prompt


def test_follow_up_keeps_filters_and_sorts(bot):
    bot.say("Tư vấn vali 24 inch")
    reply = bot.say("mẫu rẻ nhất trong đó là mẫu nào?")[0]
    assert "UZO 6101 size 24 inch" in reply and "990.000đ" in reply


def test_relaxed_search_is_logged(bot):
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali dưới 500k")
    fields = answer.log_fields()
    assert fields["filters"] == {"category": "vali", "price_max": 500000} and fields["relaxed"] == ["price"]
    assert fields["product_ids"][0] == "PIKA-PP-18"
    assert "KHÔNG có sản phẩm nào đúng yêu cầu" in bot.llm.calls[-1][-1]["content"]


def test_default_retriever_is_filtered(settings, fake_embedder):
    services = build_services(settings, embedder=fake_embedder, llm=FakeLLM())
    assert isinstance(services.retriever, FilteredRetriever)
    services.shutdown()


def test_guard_regenerates_an_invented_price(bot):
    bot.llm.script = ["Dạ vali UZO 6101 size 20 inch giá 750.000đ ạ."]  # then the normal grounded fake answer
    reply = bot.say("vali 20 inch màu vàng chanh")[0]
    assert "790.000đ" in reply and "750.000đ" not in reply
    assert len(bot.llm.calls) == 2
    assert "giá 750.000đ không có trong danh sách sản phẩm" in bot.llm.calls[-1][-1]["content"]


def test_missing_price_is_asked_once_then_sent(bot):  # P0.6-6: soft check
    bot.llm.script = ["Dạ vali UZO 6101 siêu nhẹ ạ.", "Dạ vali UZO 6101 xinh lắm ạ."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh")
    assert answer.text == "Dạ vali UZO 6101 xinh lắm ạ." and answer.guard == "regenerated"
    assert answer.problems == ["noprice"] and "thiếu giá của mẫu 6101" in bot.llm.calls[-1][-1]["content"]


def test_guard_falls_back_to_the_template(bot):
    bot.llm.script = ["Dạ giá 750.000đ ạ.", "Dạ sure, giá 760.000đ ạ."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh")
    assert answer.text.split("\n") == [
        "Dạ em gửi anh/chị các mẫu phù hợp ạ:",
        "• Vali nhựa UZO 6101 size 20 inch – 790.000đ",
        "Anh/chị muốn em tư vấn kỹ mẫu nào ạ?",
    ]
    assert answer.log_fields()["guard"] == "template" and answer.log_fields()["guard_problems"] == ["price"]


def test_answer_is_tidied_and_addresses_the_customer_like_they_do(bot):
    bot.llm.script = ["Dạ có nha khách iu~ hihi mẫu nì giá 790.000đ đó 💕💕💕"]
    reply = bot.say("bạn ơi vali 20 inch màu vàng chanh có không")[0]
    assert reply == "Dạ có nha bạn mẫu này giá 790.000đ đó 💕💕"
    assert "Xưng hô: em – bạn." in bot.llm.calls[-1][-1]["content"]


def test_answer_stats_are_logged(bot):
    bot.llm.usage = (900, 80)
    fields = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh").log_fields()
    assert {"embed_ms", "retrieve_ms", "llm_ms"} <= set(fields)
    assert (fields["llm_calls"], fields["retries"], fields["model"], fields["prompt_tokens"], fields["completion_tokens"]) == (
        1, 0, "fake-1-served", 900, 80)


def test_answer_stats_add_up_the_guard_retry(bot):
    bot.llm.usage = (900, 80)
    bot.llm.script = ["Dạ vali UZO 6101 size 20 inch giá 750.000đ ạ."]
    stats = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh").stats
    assert (stats.llm_calls, stats.prompt_tokens, stats.completion_tokens) == (2, 1800, 160)


def test_answer_stats_without_usage_and_on_failure(bot):
    fields = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch").log_fields()
    assert fields["model"] == "fake-1" and "prompt_tokens" not in fields
    bot.llm.fail, bot.llm.fail_attempts = True, 2
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali 24 inch")
    assert not answer.ok and (answer.stats.llm_calls, answer.stats.retries, answer.stats.model) == (1, 1, "")


def test_event_log_has_stage_timings(bot, caplog):
    caplog.set_level("INFO", logger="app.core.orchestrator")
    bot.say("vali 20 inch")
    record = next(r for r in caplog.records if r.getMessage() == "event handled")
    assert record.llm_calls == 1 and record.model == "fake-1" and record.embed_ms >= 0 and record.retrieve_ms >= 0


def test_unidentified_customer_is_called_anh_chi(bot):
    bot.llm.script = ["Dạ anh, vali UZO 6101 size 20 inch giá 790.000đ ạ. Anh thích màu nào ạ?"]
    reply = bot.say("Cho mình xem vali UZO 20 inch")[0]
    assert reply == "Dạ anh/chị, vali UZO 6101 size 20 inch giá 790.000đ ạ. Anh/chị thích màu nào ạ?"
    assert "Xưng hô: em – anh/chị." in bot.llm.calls[-1][-1]["content"]


def test_identification_is_stored_per_sender(bot):
    bot.llm.script = ["Dạ chị, vali UZO 6101 size 20 inch giá 790.000đ ạ."]
    assert bot.say("chị cần vali 20 inch")[0].startswith("Dạ chị,")
    assert bot.services.store.get_address(CUSTOMER) == "chị"
    for _ in range(6):  # the identifying message is long out of the history window
        bot.say("vali 20 inch màu vàng chanh")
    bot.llm.script = ["Dạ chị xem mẫu này nha"]
    assert bot.say("còn mẫu nào khác không")[0] == "Dạ chị xem mẫu này nha"
    assert "Xưng hô: em – chị." in bot.llm.calls[-1][-1]["content"]
    # another customer is not affected
    bot.llm.script = ["Dạ chị xem mẫu này nha"]
    assert bot.say("vali 20 inch", sender="3333333333333333")[0] == "Dạ anh/chị xem mẫu này nha"


def test_photo_promise_is_rewritten(bot):
    bot.llm.script = ["Dạ em gửi ảnh vali UZO 6101 size 20 inch cho anh/chị nha.",
                      "Dạ hiện em chưa gửi được ảnh ạ, anh/chị mở link sản phẩm để xem ảnh nha."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "gửi ảnh vali 20 inch màu vàng chanh cho mình")
    assert answer.guard == "regenerated" and answer.problems == ["promise", "noprice"]
    assert "không hứa gửi ảnh" in bot.llm.calls[-1][-1]["content"]


def test_repeated_promise_falls_back_to_staff(bot):
    bot.llm.script = ["Dạ em giảm giá 10% cho anh/chị nha.", "Dạ em giảm giá còn 700.000đ nha."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh giảm giá được không")
    assert answer.guard == "template"
    assert answer.text.startswith('Dạ phần này em chưa hỗ trợ được ạ, anh/chị nhắn "gặp nhân viên"')


def test_system_prompt_lists_what_v_cute_cannot_do(bot):
    bot.say("vali 20 inch")
    system = bot.llm.calls[-1][0]["content"]
    assert "Em CHƯA làm được" in system and "gửi ảnh" in system and "giữ đơn hàng" in system


def test_comparison_facts_in_prompt_and_wrong_claim_rewritten(bot):
    bot.llm.script = ["Dạ nhìn chung vali vải thường nhẹ hơn vali nhựa cùng size ạ.",
                      "Dạ nặng nhẹ tùy từng mẫu ạ, anh/chị cho em biết size để em so đúng mẫu nha."]
    answer = bot.services.orchestrator.answer(CUSTOMER, "Vali vải hay vali nhựa nhẹ hơn?")
    assert "SỰ THẬT SO SÁNH" in bot.llm.calls[0][-1]["content"]
    assert answer.guard == "regenerated" and answer.problems == ["comparison"]


def test_long_answer_is_rewritten_then_trimmed(bot):
    long = "Dạ vali UZO 6101 size 20 inch giá 790.000đ ạ.\n" + "\n".join(["• Nhẹ, bền, đẹp, dễ kéo, nhiều màu xinh. " * 4] * 4) + "\nAnh/chị thích màu nào ạ?"
    bot.llm.script = [long, long]
    answer = bot.services.orchestrator.answer(CUSTOMER, "vali 20 inch màu vàng chanh")
    assert answer.guard == "trimmed" and answer.problems == ["length"]
    assert len(answer.text.split()) <= 130 and answer.text.endswith("Anh/chị thích màu nào ạ?")


def test_relaxed_note_reads_naturally(bot):
    bot.say("vali 32 inch có không?")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "Dạ shop chưa có vali 32 inch ạ, size lớn nhất bên em là 28 inch nè" in prompt
    assert "nói rõ nó khác yêu cầu ở điểm nào" not in prompt


# -- P1-1: conversation state -------------------------------------------------------------------------------------
def _products_in(prompt):
    return re.findall(r"^Sản phẩm \d+:", prompt, re.M)


def test_referent_answers_about_the_product_shown(bot):
    bot.say("vali UZO 6101")
    state = bot.services.store.get_state(CUSTOMER)
    assert state["shown"] and state["focus"] == "UZO-6101"
    bot.say("cái đó bảo hành bao lâu?")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "KHÁCH ĐANG HỎI VỀ SẢN PHẨM: Vali nhựa UZO 6101" in prompt and len(_products_in(prompt)) == 1


def test_model_number_is_looked_up_in_the_catalog(bot):
    bot.say("vali 2103 có những màu gì")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "KHÁCH ĐANG HỎI VỀ SẢN PHẨM: Vali nhựa Hùng Phát 2103" in prompt and len(_products_in(prompt)) == 1


def test_compare_two_model_numbers(bot):
    bot.say("so sánh 2103 với 6101")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "KHÁCH ĐANG HỎI VỀ CÁC SẢN PHẨM: Vali nhựa Hùng Phát 2103, Vali nhựa UZO 6101" in prompt


def test_missing_colour_is_not_repeated_on_later_turns(bot):
    bot.say("vali nhựa 20 inch")
    bot.say("có màu tím không")
    assert "KHÔNG có sản phẩm nào đúng yêu cầu (vali nhựa, size 20 inch, màu tím)" in bot.llm.calls[-1][-1]["content"]
    bot.say("shop ở đâu vậy")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "Sản phẩm 1:" not in prompt  # a shop question gets no products (P1-3)
    assert "tím" not in prompt.split("Câu hỏi của khách")[0]


def test_trip_length_after_explicit_size(bot):
    bot.say("vali vải 28 inch")
    bot.say("đi du lịch 1 tuần nên mua size nào")
    prompt = bot.llm.calls[-1][-1]["content"]
    assert "size vali hợp nhất là 24 inch" in prompt and "đi khoảng 7 ngày" in prompt
    assert "size 28 inch" not in prompt.split("Sản phẩm 1:")[0]  # the old size is no longer a requirement


# -- P1-2: intent ----------------------------------------------------------------------------------------------------
def test_intent_is_logged_and_kept_in_the_state(bot, caplog):
    caplog.set_level("INFO", logger="app.core.orchestrator")
    bot.say("shop ở đâu vậy")
    record = next(r for r in caplog.records if r.getMessage() == "event handled")
    assert record.intent == "shop_info" and record.intent_source == "rules"
    assert bot.services.store.get_state(CUSTOMER)["last_intent"] == "shop_info"
