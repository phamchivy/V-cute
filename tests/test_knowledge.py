"""P1-4: curated knowledge files, loaded by topic, given to the model and accepted by the guard."""
from pathlib import Path

import pytest

from app.rag.answer_guard import AnswerGuard
from app.rag.knowledge import HEADER, Knowledge
from tests.conftest import CUSTOMER
from tests.test_orchestrator import bot  # noqa: F401 (fixture)

KB = Knowledge.load("config/knowledge")


def test_every_file_is_marked_for_review_and_the_mark_is_not_sent():
    files = sorted(Path("config/knowledge").glob("*.md"))
    assert {f.stem for f in files} >= {"materials", "sizes", "anti_break", "tsa", "brands", "colors", "care"}
    for f in files:
        assert f.read_text(encoding="utf-8").startswith("> Trạng thái: cần chủ shop duyệt"), f
    assert all("Trạng thái" not in text for text in KB.sections.values())


@pytest.mark.parametrize("question, topic", [
    ("vali khung nhôm có gì tốt", "materials"),
    ("đi du lịch 1 tuần nên mua size nào", "sizes"),
    ("Mình sợ nó bị vỡ lúc di chuyển ở sân bay ý ><", "anti_break"),
    ("5 màu hot trend là màu gì", "colors"),
    ("TSA là gì vậy", "tsa"),
    ("ngoài travelking bạn còn hãng nào k", "brands"),
    ("vali vải giặt thế nào", "care"),
])
def test_topics(question, topic):
    assert topic in KB.topics_for(question)


def test_goods_are_not_brands():
    assert "brands" not in KB.topics_for("giao hàng mất mấy ngày")


def test_size_guide_matches_the_plan():
    text = KB.sections["sizes"]
    assert "18–20 inch: xách tay" in text and "24 inch: đi khoảng 4–7 ngày" in text and "28 inch trở lên" in text
    assert "7 kg" in text and "tùy hãng" in text


def test_no_invented_trend_colours():
    assert "không có số liệu" in KB.sections["colors"]


def test_guard_accepts_knowledge_words():
    answer = "Dạ nhựa polycarbonate dẻo và chịu va đập tốt hơn ABS ạ."
    assert "english" in AnswerGuard().check(answer, []).kinds
    assert AnswerGuard().check(answer, [], knowledge=KB.text(["materials"])).ok


def test_knowledge_question_gets_the_section(bot):
    bot.services.orchestrator.knowledge = KB
    bot.say("vali khung nhôm có gì tốt")
    system = bot.llm.calls[-1][0]["content"]
    assert HEADER in system and "Vali khung nhôm: viền miệng bằng nhôm" in system
    bot.say("shop ở đâu vậy")
    assert HEADER not in bot.llm.calls[-1][0]["content"]


def test_knowledge_topics_are_logged(bot):
    bot.services.orchestrator.knowledge = KB
    answer = bot.services.orchestrator.answer(CUSTOMER, "đi 1 tuần nên mua size nào")
    assert "sizes" in answer.knowledge and answer.log_fields()["knowledge"] == answer.knowledge
