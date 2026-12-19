"""P0.6-3: comparison facts computed in code, claims checked against them, trip length as a soft ranking hint."""
import pytest

from app.rag.answer_guard import AnswerGuard
from app.rag.comparison import check_claims, compute_facts
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.prompt_builder import search_note, trip_note
from app.rag.query_parser import TRIP_LONG, TRIP_SHORT, TRIP_WEEK, parse, parse_conversation


@pytest.fixture
def retriever(chroma_index, fake_embedder):
    path, name = chroma_index
    r = FilteredRetriever(path, name, fake_embedder)
    r.warmup()
    return r


@pytest.fixture
def vali_facts(retriever):
    q = "Vali vải hay vali nhựa nhẹ hơn?"
    return compute_facts(retriever.retrieve(q, 6, parse(q)).products)


def test_facts_block(vali_facts):
    block = vali_facts.block()
    assert block.startswith("SỰ THẬT SO SÁNH")
    assert "Size 20 inch: nhẹ nhất Vali nhựa UZO 6101 size 20 inch (2,6 kg)" in block
    assert "Size 24 inch: nhẹ nhất Vali vải StartUp 505 size 24 inch (3,1 kg)" in block
    assert "rẻ nhất Vali nhựa UZO 6101 size 20 inch (790.000đ)" in block and "chênh 900.000đ" in block
    assert "Size 20 inch: vali vải 2,8 kg, vali nhựa 2,6-3 kg: hai loại xen kẽ nhau" in block
    assert "Size 28 inch: vali vải 4,2 kg, vali nhựa 4,5-4,6 kg: ở size này vali vải nhẹ hơn vali nhựa" in block
    assert "Cả danh sách: nhẹ nhất Vali nhựa PP Pika size 18 inch (2,4 kg)" in block


def test_q07_claim_from_p05_is_caught(vali_facts):
    q07 = ("Dạ anh/chị, nhìn chung vali vải thường nhẹ hơn vali nhựa cùng size đó ạ. Ví dụ ở size 24 inch:\n"
           "• Vali vải StartUp 505 – 1.150.000đ – nhẹ 3,1 kg.")
    problems = check_claims(q07, vali_facts)
    assert len(problems) == 1 and "vali nhựa có mẫu nhẹ bằng hoặc nhẹ hơn vali vải" in problems[0]


@pytest.mark.parametrize("answer", [
    "Ở size 28 inch vali vải nhẹ hơn vali nhựa ạ.",  # true at 28 inch
    "Vali UZO 6101 size 20 inch là mẫu nhẹ nhất ạ (2,6 kg).",
    "StartUp 505 là mẫu nhẹ nhất size 24 inch ạ.",
    "UZO 6101 nhẹ hơn 2103 ạ.",
    "Vali vải không phải lúc nào cũng nhẹ hơn vali nhựa ạ.",  # negated
    "Pika rẻ nhất trong danh sách ạ.",
    "Vali 805 đắt hơn UZO 6101 nhưng bền hơn ạ.",
])
def test_true_claims_pass(vali_facts, answer):
    assert check_claims(answer, vali_facts) == []


@pytest.mark.parametrize("answer", [
    "Vali 2103 size 20 inch là mẫu nhẹ nhất ạ.",
    "Vali 2103 nhẹ hơn UZO 6101 ạ.",
    "Ở size 20 inch vali vải nhẹ hơn vali nhựa ạ.",
    "Vali nhựa thường nhẹ hơn vali vải ạ.",
    "TravelKing 301 rẻ nhất size 20 inch ạ.",
    "UZO 6101 đắt hơn 805 ạ.",
])
def test_false_claims_are_caught(vali_facts, answer):
    assert check_claims(answer, vali_facts)


def test_guard_reports_comparisons(retriever):
    q = "vali nào nhẹ nhất"
    products = retriever.retrieve(q, 6, parse(q)).products
    report = AnswerGuard().check("Dạ vali 2103 size 28 inch là mẫu nhẹ nhất ạ, giá 1.790.000đ.", products)
    assert report.kinds == ["comparison"] and "SỰ THẬT SO SÁNH" in report.problems()[0]


def test_no_facts_without_variant_data():
    from tests.test_answer_guard import UZO

    assert compute_facts([UZO]).block() == "" and check_claims("UZO nhẹ nhất ạ", compute_facts([UZO])) == []


# -- trip length ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,sizes", [
    ("đi du lịch 3 ngày", TRIP_SHORT),
    ("đi ba ngày hai đêm", TRIP_SHORT),
    ("cuối tuần đi chơi", TRIP_SHORT),
    ("đi 1 tuần", TRIP_WEEK),
    ("công tác 5-7 ngày", TRIP_WEEK),
    ("đi 10 ngày", TRIP_LONG),
    ("đi 2 tuần", TRIP_LONG),
    ("chuyến đi dài ngày", TRIP_LONG),
    ("con đi du học", TRIP_LONG),
    ("giao hàng mấy ngày", ()),  # not a trip
    ("bảo hành 1 tháng không", ()),
])
def test_trip_length(text, sizes):
    assert parse(text).trip_sizes == sizes


def test_trip_is_soft_and_carried_over(retriever):
    q23 = "Mình có 2 triệu, muốn vali bền nhất cho chuyến đi dài ngày"
    c = parse(q23)
    assert c.trip_sizes == TRIP_LONG and c.size_inch is None and "size" not in c.filters()
    result = retriever.retrieve(q23, 6, c)
    first = result.products[0]
    assert any(v["size_inch"] == 28.0 for v in first.metadata["variants"])  # the first product fits the need
    assert any(not any(v["size_inch"] == 28.0 for v in p.metadata["variants"]) for p in result.products)  # not a filter
    assert "NHU CẦU: khách đi dài ngày (trên 1 tuần) → size vali hợp nhất là 28 inch" in search_note(result)
    assert parse_conversation("còn màu đen không", [q23]).trip_sizes == TRIP_LONG


def test_trip_hint_only_for_suitcases():
    assert trip_note(parse("balo đi du lịch 3 ngày")) == ""
    assert trip_note(parse("vali 24 inch đi 3 ngày")) == ""  # an explicit size wins
    assert "18 inch hoặc 20 inch" in trip_note(parse("vali đi 3 ngày"))


def test_short_trip_ranks_cabin_sizes_first(retriever):
    q = "vali đi công tác 2 ngày"
    result = retriever.retrieve(q, 6, parse(q))
    assert any(v["size_inch"] in TRIP_SHORT for v in result.products[0].metadata["variants"])
