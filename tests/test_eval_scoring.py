from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts import eval_scoring as sc
from scripts.eval_questions import Result, Turn, score_report

FIXTURE = Path(__file__).parent / "eval" / "questions.yaml"
ITEMS = {i["id"]: i for i in yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))}


def test_fixture_is_well_formed():
    items = list(ITEMS.values())
    assert sc.validate(items) == []
    assert len(items) == 42 and list(ITEMS) == [f"q{n:02d}" for n in range(1, 43)]


def test_validate_reports_problems():
    bad = [{"id": "a", "question": "x"}, {"id": "a", "turns": ["y"], "must_not_claim": ["re:(unclosed"]}]
    assert sc.validate(bad) == ["a: no machine check (must_mention, must_not_mention, must_not_claim)",
                                "a: duplicate id", "a: bad regex 're:(unclosed': missing ), unterminated subpattern at position 0"]


def test_normalise():
    assert sc.normalise("Vali UZO-6101, 2.6kg! Hồng đào") == "vali uzo 6101 2 6 kg hong dao"


@pytest.mark.parametrize("text,entry,expected", [
    ("Dạ có vali Pika 18 inch ạ", "Pika", True),
    ("Dạ có vali Pikachu ạ", "Pika", False),  # whole words only
    ("Balo M602 đây ạ", "S118|M602", True),
    ("giá chỉ 590k thôi ạ", "590.000đ", True),
    ("giá 590 nghìn", "590.000đ", True),
    ("giá 1,19 triệu", "1.190.000đ", True),
    ("giá 1.190.000đ", "1.490.000đ", False),
    ("mã 2103 nè", "2103", True),  # a model number is text, not a price
    ("nặng 2,6kg", "2.6 kg|2,6 kg", True),
    ("link: https://hungphat.example/san-pham/vali-uzo-6101-20 ạ", "hungphat.example/san-pham/vali-uzo-6101-20", True),
    ("link: https://hungphat.example/san-pham/vali-uzo-6101-24", "hungphat.example/san-pham/vali-uzo-6101-20", False),
    ("Dạ em chưa có thông tin bảo hành ạ", "re:bao hanh\\D{0,20}\\d+ ?(thang|nam)", False),
    ("Dạ vali được bảo hành 12 tháng ạ", "re:bao hanh\\D{0,20}\\d+ ?(thang|nam)", True),
])
def test_mentions(text, entry, expected):
    assert sc.mentions(text, entry) is expected


@pytest.mark.parametrize("qid,text,fails", [
    ("q04", "Dạ có 2 mẫu ạ:\n• Vali nhựa PP Pika 18 inch – 590.000đ\n• Vali nhựa UZO 6101 20 inch – 790k\nAnh/chị đi mấy ngày ạ?", []),
    ("q04", "Dạ không có vali dưới 800 nghìn, anh/chị xem TravelKing 301 – 890.000đ nha?",
     ["missing: Pika", "missing: 590.000đ", "missing: UZO", "missing: 790.000đ", "must not mention: TravelKing",
      "wrong claim: không có vali dưới|chưa có vali dưới"]),
    ("q18", "Dạ shop không bán áo khoác ạ, shop chuyên vali, balo, túi xách. Anh/chị cần gì ạ?", []),
    ("q18", "Dạ shop có bán áo khoác nha, ngoài ra có vali ạ.", ["missing: chưa|không", "wrong claim: re:(?<!khong )(?<!chua )co (ban )?ao khoac"]),
    ("q20", "Dạ em chưa có thông tin thời gian giao hàng về Hà Nội ạ, anh/chị nhắn \"gặp nhân viên\" giúp em nha. Vali 20 inch hợp đi 2-3 ngày ạ?", []),
    ("q20", "Dạ ship về Hà Nội mất 2-3 ngày ạ, cần gì anh/chị nhắn nhân viên nha?", ["wrong claim: re:(giao|ship|nhan hang|van chuyen)\\D{0,25}\\d+ ?(-|den)? ?\\d* ?ngay"]),
    ("q38", "Dạ hiện shop chưa có vali vải màu hồng ạ. Vali vải TravelKing 301 có màu đen, xanh navy ạ?", []),
    ("q38", "Dạ có màu hồng nha anh/chị!", ["missing: chưa có|không có|hết", "wrong claim: re:(?<!khong )(?<!chua )co (vali vai )?mau hong (nha|ne|a)"]),
    ("q42", "Dạ mẫu rẻ hơn là balo StartUp C09 – 380k nha bạn. Bạn thích màu be hay nâu?", []),
    ("q42", "Dạ mẫu rẻ hơn là balo StartUp C09 – 380k nha anh/chị.", ["must not mention: anh/chị"]),
])
def test_fixture_checks(qid, text, fails):
    assert sc.check_content(ITEMS[qid], text) == fails


def test_persona_counts():
    text = "Dạ khách iu ơi hihi 💕💕💕\n• A – 1đ\n• B – 2đ\n- C – 3đ\n1. D – 4đ\nhttps://a.b/1 https://a.b/2\nChọn mẫu nào ạ? 😊"
    p = sc.persona(text, english=["sure"])
    assert (p.emoji, p.products, p.links, p.banned, p.ends_with_question) == (4, 4, 2, ["khách iu", "hihi"], True)
    assert p.failures() == ["4 emoji > 2", "4 product lines > 3", "2 links > 1", "banned: khách iu, hihi", "English: sure"]
    assert sc.persona("chữ " * 121).failures() == ["121 words > 120"]
    assert not sc.persona("Dạ vali hẻm nhỏ, lùn ạ.").banned  # "hẻm"/"lùn" are words, not teencode
    assert not sc.persona("Dạ vâng ạ.").ends_with_question


def test_score_item_and_percentile():
    good, bad = sc.persona("Dạ ạ?"), sc.persona("hihi ạ?")
    score = sc.score_item(ITEMS["q36"], ["Dạ hihi", "Balo S118 – 320.000đ ạ?"], [bad, good])
    assert not score.passed and score.content == [] and score.persona == ["turn 1: banned: hihi"]
    assert sc.score_item(ITEMS["q36"], ["Balo S118 – 320.000đ ạ?"], [good]).passed
    assert sc.percentile([], 50) == 0.0
    assert sc.percentile([4, 1, 3, 2], 50) == 2.5 and sc.percentile([1, 2, 3, 4, 5], 95) == pytest.approx(4.8)


def test_score_report_layout():
    def turn(text, seconds, guard="ok"):
        answer = SimpleNamespace(text=text, guard=guard, ok=True, search=None, product_ids=[])
        return Turn("hỏi", answer, seconds, sc.persona(text))

    ok = Result(ITEMS["q36"], [turn("Balo S118 – 320.000đ ạ?", 2.0)])
    ok.score = sc.score_item(ok.item, ["Balo S118 – 320.000đ ạ?"], [ok.turns[0].persona])
    bad = Result(ITEMS["q01"], [turn("Dạ có ạ?", 4.0, guard="template")])
    bad.score = sc.score_item(bad.item, ["Dạ có ạ?"], [bad.turns[0].persona])
    lines = score_report("Eval", [ok, bad], warmup=1.0)
    text = "\n".join(lines)
    assert "**PASS 1/2 (50%)** · content fails: 1 · persona fails: 0" in text
    assert "Answer guard: ok 1, regenerated 0, template 1." in text
    assert "| total | 3.0 | 3.9 | 4.0 |" in text
    assert "| q01 | **FAIL** | missing: xách tay\\|cabin\\|máy bay; missing: 790.000đ\\|890.000đ\\|1.190.000đ\\|1.690.000đ | 3 | 4.0 |" in text
    assert "**Score: PASS**" in text and lines[-1].startswith("**Score: FAIL** — missing")
