"""P1-5: structured answers: the model picks candidates by label, the code renders the product facts."""
import json
import re

import pytest
import responses

from app.main import create_app
from app.rag import structured as sa
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.retriever import RetrievedProduct
from app.services import build_services
from tests.conftest import CUSTOMER
from tests.test_orchestrator import SEND_URL, Bot, FakeLLM

GROUP_DOC = """Tên sản phẩm: Vali vải TravelKing 066 (có 2 size)
Loại: vali vải (không phải vali nhựa, không có khung nhôm)
Thương hiệu: TravelKing
Tính năng chung: Chất liệu Polyester, chống thấm nước; Khóa số TSA bảo mật cao; Ốp góc bảo vệ vali
Các size:
- 20 inch: Giá: liên hệ; Trọng lượng: 2.7kg; Dung tích: 34; Màu sắc: Đen, Xám; Link: https://example.vn/066/
- 24 inch: Giá: 1.290.000đ; Trọng lượng: 3.2kg; Dung tích: 70; Link: https://example.vn/066/
Bảo hành: 4 năm
Mô tả: Vali vải siêu nhẹ."""
GROUP = RetrievedProduct(
    "HP_066", "Vali vải TravelKing 066", 0.9, GROUP_DOC,
    {"variants": [{"name": "Vali vải TravelKing 066 (20 inch)", "size_inch": 20.0, "family_name": "Vali vải TravelKing 066"},
                  {"name": "Vali vải TravelKing 066 (24 inch)", "size_inch": 24.0, "family_name": "Vali vải TravelKing 066"}]})
SINGLE = RetrievedProduct("HP_M602", "Balo laptop Marcello M602", 0.8, """Tên sản phẩm: Balo laptop Marcello M602
Kích thước: Laptop 15.6 inch
Màu sắc: Đen
Giá: 650.000đ
Tính năng: Ngăn laptop chống sốc; Cổng sạc USB
Trọng lượng: 0.9kg
Link: https://example.vn/m602/""", {})


# -- parsing ------------------------------------------------------------------------------------------------------
def test_parse_maps_labels_and_drops_unknown_and_duplicates():
    raw = '```json\n{"message": "Dạ", "products": [{"id": "P2", "size": "24 inch", "reason": "nhẹ"}, ' \
          '{"id": "P9"}, {"id": "p2"}, {"id": "P1"}], "ask": ""}\n```'
    reply = sa.parse_reply(raw, n_candidates=2, max_products=2)
    assert [(p.index, p.size, p.reason) for p in reply.picks] == [(1, 24.0, "nhẹ"), (0, None, "")]
    assert reply.dropped == ["P9", "p2"]


def test_parse_respects_max_products():
    reply = sa.parse_reply('{"message": "x", "products": ["P1", "P2", "P3"]}', 3, 1)
    assert [p.index for p in reply.picks] == [0] and reply.dropped == ["P2", "P3"]


@pytest.mark.parametrize("raw", ["Dạ shop gợi ý vali 066 nha", '{"message": ', "[1, 2]", '{"products": "x"}', ""])
def test_parse_rejects_non_json(raw):
    assert sa.parse_reply(raw, 2, 2) is None


def test_parse_accepts_text_around_the_object():
    reply = sa.parse_reply('Đây: {"message": "Dạ em chào", "products": [], "ask": "Đi mấy ngày ạ?"} xong', 2, 2)
    assert reply.message == "Dạ em chào" and reply.ask == "Đi mấy ngày ạ?" and not reply.picks


# -- rendering ----------------------------------------------------------------------------------------------------
def test_card_reads_the_group_document():
    c = sa.card(GROUP)
    assert c.name == "Vali vải TravelKing 066" and c.warranty == "4 năm"
    assert [(s.inch, s.price, s.weight) for s in c.sizes] == [(20.0, "liên hệ", "2.7kg"), (24.0, "1.290.000đ", "3.2kg")]


def test_line_for_a_chosen_size_has_its_own_facts():
    line, link = sa.product_line(GROUP, fallback_sizes=[24])
    assert line == "• Vali vải TravelKing 066 (24 inch): 1.290.000đ, 3.2kg, 70 lít, khóa TSA, ốp góc chống va đập, bảo hành 4 năm"
    assert link == "https://example.vn/066/"


def test_line_without_a_customer_size_lists_each_size():
    line, _ = sa.product_line(GROUP, size=20)  # the model's size does not hide the other size
    assert line.splitlines() == [
        "• Vali vải TravelKing 066: khóa TSA, ốp góc chống va đập, bảo hành 4 năm",
        "  – 20 inch: 2.7kg, 34 lít",
        "  – 24 inch: 1.290.000đ, 3.2kg, 70 lít",
    ]


def test_long_size_range_is_summarised():
    sizes = [f"- {n} inch: Giá: {p}; Trọng lượng: {w}kg" for n, p, w in
             ((18, "690.000đ", 2.4), (20, "790.000đ", 2.6), (24, "990.000đ", 3.2), (28, "1.190.000đ", 4))]
    doc = "Tên sản phẩm: Vali nhựa X (có 4 size)\nCác size:\n" + "\n".join(sizes)
    p = RetrievedProduct("X", "Vali nhựa X", 0.5, doc, {})
    assert sa.product_line(p)[0] == "• Vali nhựa X: size 18/20/24/28 inch, giá từ 690.000đ, 2.4–4kg"
    assert sa.product_line(p, size=24)[0] == "• Vali nhựa X (24 inch): 990.000đ, 3.2kg"


def test_features_follow_the_question_and_priorities_colours_only_when_asked():
    line, _ = sa.product_line(GROUP, fallback_sizes=[20], priorities=["chong vo"])
    assert "ốp góc chống va đập, khóa TSA" in line and "màu" not in line
    line, _ = sa.product_line(GROUP, fallback_sizes=[20], question="có màu gì")
    assert "màu Đen, Xám" in line


def test_feature_wordings():
    assert sa.feature_labels(["Ốp bảo vệ tăng cường ở các góc", "Bánh xe xoay 360°êm ái"]) == [
        "ốp góc chống va đập", "bánh xe xoay 360°"]


def test_ask_already_in_the_message_is_not_repeated():
    reply = sa.Reply("Dạ em hiểu ạ. Chị ưu tiên vali nhẹ hay bền ạ?", [], "Chị ưu tiên vali nhẹ hay bền ạ?")
    assert sa.render(reply, [])[0] == "Dạ em hiểu ạ. Chị ưu tiên vali nhẹ hay bền ạ?"


def test_single_product_line():
    line, link = sa.product_line(SINGLE)
    assert line == "• Balo laptop Marcello M602: Laptop 15.6 inch, 650.000đ, 0.9kg, cổng sạc USB, ngăn laptop"
    assert link == "https://example.vn/m602/"


def test_render_joins_message_lines_one_link_and_ask():
    reply = sa.Reply("Dạ anh/chị đi 1 tuần thì 24 inch là vừa ạ.", [sa.Pick(0, 24.0, "Nhẹ, nhét thêm đồ dễ."),
                                                                   sa.Pick(1, None, "")], "Anh/chị thích màu tối không ạ?")
    text, shown = sa.render(reply, [GROUP, SINGLE], fallback_sizes=[24])
    assert text.splitlines() == [
        "Dạ anh/chị đi 1 tuần thì 24 inch là vừa ạ.",
        "• Vali vải TravelKing 066 (24 inch): 1.290.000đ, 3.2kg, 70 lít, khóa TSA, ốp góc chống va đập, bảo hành 4 năm",
        "  Nhẹ, nhét thêm đồ dễ.",
        "• Balo laptop Marcello M602: Laptop 15.6 inch, 650.000đ, 0.9kg, cổng sạc USB, ngăn laptop",
        "Link: https://example.vn/066/",
        "Anh/chị thích màu tối không ạ?",
    ]
    assert shown == [GROUP, SINGLE]


def test_render_does_not_repeat_the_previous_link():
    reply = sa.Reply("Dạ", [sa.Pick(0)], "")
    text, _ = sa.render(reply, [GROUP], last_bot="Link: https://example.vn/066/")
    assert "http" not in text


# -- end to end ---------------------------------------------------------------------------------------------------
class JsonLLM(FakeLLM):
    """Answers in the P1-5 JSON format with the first candidate, unless scripted."""

    def chat(self, messages):
        self.calls.append(messages)
        if self.script:
            return self.script.pop(0)
        user = next((m["content"] for m in reversed(messages) if m["role"] == "user" and "[P" in m["content"]),
                    messages[-1]["content"])
        labels = re.findall(r"^\[(P\d+)\]", user, re.M)
        products = [{"id": labels[0], "size": None, "reason": "Hợp nhu cầu của anh/chị ạ."}] if labels else []
        return json.dumps({"message": "Dạ em gợi ý mẫu này nha.", "products": products, "ask": ""}, ensure_ascii=False)


@pytest.fixture
def jbot(settings, chroma_index, fake_embedder):
    path, name = chroma_index
    settings = settings.model_copy(update={"llm_answer_format": "json"})
    llm = JsonLLM()
    services = build_services(settings, retriever=FilteredRetriever(path, name, fake_embedder), llm=llm)
    services.warmup()
    app = create_app(settings, services, warmup=False)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.post(SEND_URL, json={"message_id": "mid.x"})
        yield Bot(app.test_client(), services, llm, rsps)
    services.shutdown()


def test_json_answer_is_rendered_from_data(jbot):
    (reply,) = jbot.say("vali nhựa 20 inch có khóa TSA")
    prompt = jbot.llm.calls[-1][-1]["content"]
    assert "[P1]" in prompt and '"products"' in prompt and "Sản phẩm 1:" not in prompt
    lines = reply.splitlines()
    assert lines[0] == "Dạ em gợi ý mẫu này nha."
    assert lines[1].startswith("• Vali nhựa") and "20 inch" in lines[1] and "đ" in lines[1]
    assert "HP_" not in reply and "P1" not in reply
    state = jbot.services.store.get_state(CUSTOMER)
    assert state["shown"]


def test_invalid_json_is_retried_once(jbot):
    jbot.llm.script = ["Dạ shop gợi ý vali nhựa nha"]
    (reply,) = jbot.say("vali nhựa 20 inch")
    assert len(jbot.llm.calls) == 2 and "không đúng định dạng" in jbot.llm.calls[-1][-1]["content"]
    assert reply.startswith("Dạ em gợi ý mẫu này nha.") and "• Vali nhựa" in reply


def test_invalid_json_twice_falls_back_to_rendered_template(jbot):
    jbot.llm.script = ["không phải json", "vẫn không phải"]
    (reply,) = jbot.say("vali nhựa 20 inch")
    assert reply.startswith("Dạ em gửi anh/chị mẫu phù hợp ạ:") and "• Vali nhựa" in reply


def test_unknown_label_is_dropped(jbot):
    jbot.llm.script = [json.dumps({"message": "Dạ em gợi ý mẫu này ạ.", "products": [{"id": "P7"}], "ask": ""},
                                  ensure_ascii=False)]
    (reply,) = jbot.say("vali nhựa 20 inch")
    # P7 does not exist; the plan presents a product, so the top candidate is shown instead
    assert reply.startswith("Dạ em gợi ý mẫu này ạ.\n• Vali nhựa") and "P7" not in reply


def test_no_pick_on_a_knowledge_turn_stays_without_products(jbot):
    jbot.llm.script = [json.dumps({"message": "Dạ vali 20 inch thường được xách tay lên máy bay ạ.", "products": [],
                                   "ask": ""}, ensure_ascii=False)]
    (reply,) = jbot.say("TSA là gì vậy shop")
    assert "•" not in reply


def test_invented_price_in_the_message_is_corrected(jbot):
    jbot.llm.script = [json.dumps({"message": "Dạ mẫu này chỉ 99.000đ thôi ạ.", "products": [{"id": "P1"}], "ask": ""},
                                  ensure_ascii=False)]
    (reply,) = jbot.say("vali nhựa 20 inch")
    assert "99.000" not in reply and "Lỗi" not in reply
    assert "giá 99.000đ" in jbot.llm.calls[-1][-1]["content"]  # the correction note names the problem
    assert reply.startswith("Dạ em gợi ý mẫu này nha.")


def test_render_drops_a_reason_that_repeats_the_message():
    reply = sa.Reply("Dạ mẫu này nhẹ, nhiều ngăn, hợp đi ngắn ngày ạ.", [sa.Pick(0, 20.0, "nhẹ, nhiều ngăn, hợp đi ngắn ngày")], "")
    text, _ = sa.render(reply, [GROUP], fallback_sizes=[20])
    assert len(text.splitlines()) == 3  # message, product line, link


def test_guard_flags_invented_colours():
    from app.rag.answer_guard import AnswerGuard, unsourced_colors
    assert unsourced_colors("Dạ mẫu này có 3 màu xám, đen và xanh dương nha.", GROUP_DOC) == ["xanh dương"]
    assert unsourced_colors("Dạ mẫu này có 3 màu xám, đen nha. Em cam kết chính hãng.", GROUP_DOC) == []
    assert unsourced_colors("Vali màu hồng xinh lắm ạ", "") == ["hồng"]
    assert unsourced_colors("Vali hồng xinh lắm ạ", "") == []  # not a sentence about colour
    report = AnswerGuard().check("Dạ mẫu này có màu tím nha.", [GROUP])
    assert report.kinds == ["color"] and "Màu sắc" in report.problems()[0]
    assert AnswerGuard().check("Dạ mẫu này có màu tím nha.", [GROUP], ["có màu tím không"]).ok


def test_complete_short_result_shows_every_product(jbot):
    (reply,) = jbot.say("Balo nào dưới 400k?")
    assert reply.count("• ") == 2  # the fake model picks one; the catalog has exactly two under 400k


def test_generic_closing_question_is_dropped_and_message_starts_with_da():
    reply = sa.Reply("Shop của em có mẫu này ạ.", [sa.Pick(0)], "Anh/chị có ưng mẫu nào không ạ?")
    text, _ = sa.render(reply, [GROUP], fallback_sizes=[20])
    assert text.startswith("Dạ shop của em có mẫu này ạ.") and "ưng mẫu nào" not in text
    reply = sa.Reply("Dạ", [sa.Pick(0)], "Anh/chị đi mấy ngày ạ?")
    assert sa.render(reply, [GROUP], fallback_sizes=[20])[0].endswith("Anh/chị đi mấy ngày ạ?")


def test_product_already_shown_is_not_printed_again_unless_asked_about():
    reply = sa.Reply("Dạ mẫu này bảo hành theo hãng ạ.", [sa.Pick(0, None, "Hợp đi ngắn ngày")], "")
    text, shown = sa.render(reply, [GROUP], fallback_sizes=[20], question="cái đó có tốt không",
                            repeated=["HP_066"], last_bot="Link: https://example.vn/066/")
    assert text == "Dạ mẫu này bảo hành theo hãng ạ." and shown == [GROUP]
    text, _ = sa.render(reply, [GROUP], fallback_sizes=[20], question="cái đó nặng bao nhiêu", repeated=["HP_066"])
    assert "2.7kg" in text and "Hợp đi ngắn ngày" not in text


def test_carry_on_claim_for_large_suitcase():
    from app.rag.answer_guard import AnswerGuard, carry_on_claims
    assert carry_on_claims("Dạ vali 24 inch này nhẹ, xách tay lên máy bay tiện lắm ạ.")
    assert not carry_on_claims("Dạ vali 24 inch không xách tay được, anh/chị ký gửi nha.")
    assert not carry_on_claims("Dạ vali 20 inch xách tay lên máy bay được ạ.")
    assert "service" in AnswerGuard().check("Dạ vali 24 inch xách tay lên máy bay được nha.", [GROUP]).kinds


def test_hours_claims_follow_shop_info():
    from app.rag.answer_guard import hours_claims
    shop = "- Nhân viên trực chat: **8h00 – 24h00** hằng ngày."
    assert hours_claims("Dạ nhân viên shop trực 24/7 nha.", shop)
    assert hours_claims("Dạ nhân viên trực từ 9h đến 21h ạ.", shop)
    assert not hours_claims("Dạ nhân viên trực từ 8h đến 24h hằng ngày ạ.", shop)
    assert not hours_claims("Dạ ship Hà Nội khoảng 2 giờ ạ.", shop)  # not about staff hours
    assert not hours_claims("Dạ nhân viên trực 24/7 nha.", "")


def test_drop_questions_keeps_statements():
    assert sa.drop_questions("Dạ em hiểu ạ. Anh/chị đi mấy ngày ạ? Em sẽ tư vấn nha.") == "Dạ em hiểu ạ. Em sẽ tư vấn nha."


def test_relaxed_colour_note_does_not_deny_the_colour():
    from app.rag.prompt_builder import search_note
    from app.rag.query_parser import QueryConstraints
    from app.rag.retriever import SearchResult
    bare = RetrievedProduct("X", "Vali X", 0.5, "Tên sản phẩm: Vali X", {})
    note = search_note(SearchResult([bare], constraints=QueryConstraints(category="vali", colors=("hồng",)), filtered=True,
                                    relaxed=("colors",)))
    assert "chưa có thông tin" in note and "KHÔNG nói shop không có" in note


def test_shop_fact_completion():
    from app.rag.shop_facts import complete_fact, fact_value
    shop = ("- Bán online qua Page; cửa hàng: **Ngõ 5 Hoàng Quốc Việt, Hà Nội**.\n- Hotline: **0967 384 740**.\n"
            "- Nhân viên trực chat: **8h00 – 24h00** hằng ngày.")
    assert fact_value(shop, "address") == "Ngõ 5 Hoàng Quốc Việt, Hà Nội"
    assert fact_value(shop, "hours") == "8h00 – 24h00" and fact_value(shop, "contact") == "0967 384 740"
    out = complete_fact("Dạ shop bán online qua Page ạ.", shop, "address")
    assert out.endswith("Cửa hàng của shop ở Ngõ 5 Hoàng Quốc Việt, Hà Nội ạ.")
    kept = "Dạ cửa hàng ở Ngõ 5 Hoàng Quốc Việt, Hà Nội ạ."
    assert complete_fact(kept, shop, "address") == kept
    assert complete_fact("Dạ ok", shop, "shipping") == "Dạ ok"
