import pytest

from app.rag.answer_guard import AnswerGuard, correction_note, english_words, safe_answer
from app.rag.query_parser import QueryConstraints
from app.rag.retriever import RetrievedProduct, SearchResult

UZO = RetrievedProduct(
    id="UZO-6101", name="Vali nhựa UZO 6101", score=0.9,
    document=("Tên sản phẩm: Vali nhựa UZO 6101 (có 2 size)\nThương hiệu: UZO\nCác size:\n"
              "- 20 inch (mã UZO-6101-20): Giá: 790.000đ; Màu sắc: Vàng chanh, Xanh mint, Hồng đào; "
              "Link: https://hungphat.example/san-pham/vali-uzo-6101-20\n"
              "- 24 inch (mã UZO-6101-24): Giá: 990.000đ; Màu sắc: Vàng chanh"),
    metadata={"variants": [{"id": "UZO-6101-20", "name": "Vali nhựa UZO 6101 size 20 inch", "price": 790000},
                           {"id": "UZO-6101-24", "name": "Vali nhựa UZO 6101 size 24 inch", "price": 990000}]},
    variant_ids=("UZO-6101-20", "UZO-6101-24"),
)
M602 = RetrievedProduct(
    id="MC-M602", name="Balo laptop Marcello M602", score=0.8,
    document="Tên sản phẩm: Balo laptop Marcello M602\nGiá: 590.000đ\nTính năng: Ngăn laptop chống sốc 15.6 inch; Cổng sạc USB",
    metadata={"name": "Balo laptop Marcello M602", "price": 590000},
)
guard = AnswerGuard()


@pytest.mark.parametrize("answer", [
    "Dạ mẫu UZO 6101 size 20 inch giá 790.000đ, size 24 inch giá 990.000đ ạ. Anh/chị thích màu nào ạ?",
    "Dạ UZO 20 inch chỉ 790k, rẻ hơn bản 24 inch 200k ạ.",  # 990k - 790k
    "Dạ trong tầm 1 triệu thì có UZO 6101 ạ.",  # the customer's budget
    "Dạ balo M602 có ngăn laptop 15.6 inch, cổng sạc USB, giá 590 nghìn ạ. Link: https://hungphat.example/x-y",
    "Dạ vali 28 inch hợp đi dài ngày ạ, còn size 20 inch xách tay được.",  # general size advice
])
def test_clean_answers_pass(answer):
    report = guard.check(answer, [UZO, M602], ["vali tầm 1 triệu"])
    assert report.ok, report.problems()


def test_invented_price_is_caught():
    report = guard.check("Dạ UZO 20 inch giá 750.000đ, bản 24 inch 1tr2 ạ.", [UZO], ["vali UZO"])
    assert report.bad_prices == [750000, 1200000] and report.kinds == ["price"]
    assert "giá 750.000đ không có trong danh sách sản phẩm" in correction_note(report)


def test_invented_size_is_caught():
    report = guard.check("Dạ UZO còn bản 26 inch nữa ạ.", [UZO], ["vali UZO"])
    assert report.bad_sizes == [26.0] and not report.ok


def test_size_from_the_question_is_allowed():
    assert guard.check("Dạ shop chưa có vali 26 inch ạ.", [UZO], ["có vali 26 inch không"]).ok


@pytest.mark.parametrize("text,expected", [
    ("Should bạn thắc mắc thì nhắn em nha", ["should"]),
    ("em không dám trả lời bừa làm bạn misunderstand", ["misunderstand"]),
    ("Dạ sure nha, very nice", ["sure", "very", "nice"]),
    ("Dạ size 20 inch có khóa TSA, cổng USB, ngăn laptop, ship toàn quốc ạ, V-Cute gửi link nha", []),
    ("Dạ anh chi xem mau nay nha, gia tot lam", []),  # Vietnamese typed without diacritics
])
def test_english_words(text, expected):
    assert english_words(text) == expected


def test_brand_names_from_context_are_not_english():
    report = guard.check("Dạ mẫu Marcello M602 rất hợp ạ.", [M602], ["balo laptop"])
    assert report.ok
    assert guard.check("Dạ mẫu TravelKing cũng hợp ạ.", [M602], ["balo laptop"]).english == ["travelking"]


def test_safe_answer_lists_context_products():
    text = safe_answer([UZO, M602], "anh/chị")
    assert text.split("\n") == [
        "Dạ em gửi anh/chị các mẫu phù hợp ạ:",
        "• Vali nhựa UZO 6101 size 20 inch – 790.000đ",
        "• Vali nhựa UZO 6101 size 24 inch – 990.000đ",
        "• Balo laptop Marcello M602 – 590.000đ",
        "Anh/chị muốn em tư vấn kỹ mẫu nào ạ?",
    ]
    assert guard.check(text, [UZO, M602]).ok  # the fallback itself passes the guard


def test_safe_answer_relaxed_and_empty():
    relaxed = SearchResult([UZO], QueryConstraints(category="vali", price_max=500000), filtered=True, relaxed=("price",))
    assert safe_answer([UZO], "bạn", relaxed).startswith("Dạ shop chưa có mẫu đúng yêu cầu (vali, giá dưới 500.000đ) ạ")
    assert safe_answer([], "bạn").startswith("Dạ em chưa tìm thấy mẫu phù hợp ạ. Bạn nhắn")
