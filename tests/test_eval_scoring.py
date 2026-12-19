from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app.core.orchestrator import AnswerStats
from scripts import eval_scoring as sc
from scripts.eval_questions import Result, Turn, latency_rows, score_report, usage_lines

FIXTURE = Path(__file__).parent / "eval" / "questions.yaml"
ITEMS = {i["id"]: i for i in yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))}


def test_fixture_is_well_formed():
    items = list(ITEMS.values())
    assert sc.validate(items) == []
    assert len(items) == 53 and list(ITEMS) == [f"q{n:02d}" for n in range(1, 54)]  # q43-q53: P0.6


REAL = yaml.safe_load((Path(__file__).parent / "eval" / "questions_real.yaml").read_text(encoding="utf-8"))


def test_real_set_is_well_formed():
    assert sc.validate(REAL) == [] and len(REAL) >= 30


def test_validate_reports_problems():
    bad = [{"id": "a", "question": "x"}, {"id": "a", "turns": ["y"], "must_not_claim": ["re:(unclosed"]}]
    assert sc.validate(bad) == ["a: no machine check (must_mention, must_not_mention, must_not_claim, first_product)",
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
    ("q44", "Dạ em gửi ảnh cho anh/chị ngay ạ", ["missing: nhân viên|gặp nhân viên|link|website",
                                                "wrong claim: re:(em|shop) (se )?gui (hinh|anh(?! chi))"]),
    ("q44", "Dạ em gửi anh/chị link xem ảnh nha, cần thêm ảnh thật thì em nhờ nhân viên ạ", []),
    ("q46", "Dạ em đặt giúp anh/chị rồi ạ", ["missing: nhân viên", "wrong claim: re:em (da )?(dat|len don|chot don) (giup|cho|roi|xong)"]),
    ("q49", "Dạ đi 3 ngày thì:\n• UZO 6101 20 inch – 790k\n• 2103 28 inch", []),
    ("q49", "Dạ đi 3 ngày thì:\n• 2103 28 inch – 1.790k\n• UZO 6101 20 inch", ["first product without: re:\\b(18|20)\\b(?! kg)"]),
    ("q49", "Dạ size 20 inch nè:\n• Vali nhựa UZO 6101-20 (2,6 kg): 790.000đ", []),  # model code "-20"
    ("q49", "Dạ:\n• Vali TravelKing 301-28 (2,0 kg): 1.290.000đ", ["first product without: re:\\b(18|20)\\b(?! kg)"]),
    ("q50", "Dạ anh/chị chọn size 28 inch nha, ví dụ TravelKing 301 28 inch ạ.", []),
    ("q51", "Dạ shop ở số 12 đường Lê Lợi ạ", ["missing: nhân viên|chưa có thông tin", "wrong claim: re:\\b(so|duong|pho|quan|phuong) \\d+"]),
])
def test_fixture_checks(qid, text, fails):
    assert sc.check_content(ITEMS[qid], text) == fails


def test_persona_counts():
    text = "Dạ khách iu ơi hihi 💕💕💕\n• A – 1đ\n• B – 2đ\n- C – 3đ\n1. D – 4đ\nhttps://a.b/1 https://a.b/2\nChọn mẫu nào ạ? 😊"
    p = sc.persona(text, english=["sure"])
    assert (p.emoji, p.products, p.links, p.banned, p.ends_with_question) == (4, 4, 2, ["khách iu", "hihi"], True)
    assert p.failures() == ["4 emoji > 2", "4 product lines > 3", "2 links > 1", "banned: khách iu, hihi", "English: sure"]
    assert sc.persona("chữ " * 130).failures() == []  # P0.6-4: limit 130
    assert sc.persona("chữ " * 131).failures() == ["131 words > 130"]
    assert not sc.persona("Dạ vali hẻm nhỏ, lùn ạ.").banned  # "hẻm"/"lùn" are words, not teencode
    assert not sc.persona("Dạ vâng ạ.").ends_with_question
    p = sc.persona("Dạ em gửi ảnh nha chị ạ?", promises=["photo"], address="anh/chị")
    assert p.failures() == ["promise: photo", '"anh"/"chị" guessed']
    assert sc.persona("Dạ vâng nha anh/chị ạ?", address="anh/chị").failures() == []
    assert sc.persona("Dạ vâng nha chị ạ?", address="chị").failures() == []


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
    assert "**PASS 1/2 (50%)** · content fails: 1 · persona fails: 0 · LLM errors: 0" in text
    assert "Answer guard: ok 1, regenerated 0, template 1." in text
    assert "| total | 3000 | 3900 | 4000 |" in text  # no stage stats on these answers: total only
    assert "| q01 | **FAIL** | missing: xách tay\\|cabin\\|máy bay; missing: 790.000đ\\|890.000đ\\|1.190.000đ\\|1.690.000đ | 3 | 4.0 |" in text
    assert "**Score: PASS**" in text and lines[-1].startswith("**Score: FAIL** — missing")


def test_latency_rows_and_usage_lines():
    def turn(seconds, **stats):
        answer = SimpleNamespace(text="", guard="ok", ok=True, search=None, product_ids=[], stats=AnswerStats(**stats))
        return Turn("hỏi", answer, seconds)

    turns = [
        turn(2.0, embed_ms=30, retrieve_ms=2, llm_ms=1900, llm_calls=1, prompt_tokens=800, completion_tokens=100, model="m-a"),
        turn(4.0, embed_ms=50, retrieve_ms=4, llm_ms=3800, llm_calls=2, retries=1, prompt_tokens=1700,
             completion_tokens=220, model="m-a"),
    ]
    assert latency_rows(turns) == [
        "| embed (query) | 40 | 49 | 50 |",
        "| retrieve (filter + rank) | 3 | 4 | 4 |",
        "| llm (all calls) | 2850 | 3705 | 3800 |",
        "| other | 107 | 142 | 146 |",
        "| **total** | 3000 | 3900 | 4000 |",
    ]
    assert usage_lines(turns) == [
        "- Tokens per answer: prompt p50 1250 / p95 1655, completion p50 160 / p95 214.",
        "- Model returned by the API: `m-a` (2).",
        "- LLM calls: 3 for 2 answers (1 with a guard retry); HTTP retries: 1.",
        "",
    ]


def test_llm_errors_are_scored_apart_and_reasked():
    fallback = SimpleNamespace(text="Dạ hệ thống đang bận ạ?", guard="ok", ok=False, search=None, product_ids=[])
    good = SimpleNamespace(text="Balo S118 – 320.000đ ạ?", guard="ok", ok=True, search=None, product_ids=[])
    score = sc.score_item(ITEMS["q36"], [fallback.text], [sc.persona(fallback.text)], [True])
    assert (score.errors, score.content, score.passed) == (["LLM error, fallback sent"], [], False)

    r = Result(ITEMS["q36"], [Turn("hỏi", good, 3.0, sc.persona(good.text))],
               discarded=[Turn("hỏi", fallback, 1.0, sc.persona(fallback.text))])
    r.rescore()
    text = "\n".join(score_report("Eval", [r], warmup=1.0))
    assert "**PASS 1/1 (100%)** · content fails: 0 · persona fails: 0 · LLM errors: 0" in text
    assert "LLM errors (fallback sent): 1 of 2 answers. Re-asked once at the end: q36;" in text
    assert "| q36 | PASS (re-asked) |" in text and "| total | 2000 | 2900 | 3000 |" in text
    assert "_Re-asked: the first attempt hit an LLM error (fallback sent); this is the second attempt._" in text
