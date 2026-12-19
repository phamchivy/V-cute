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
    "Dạ trong tầm 1 triệu thì có UZO 6101 (790k) ạ.",  # the customer's budget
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
    report = guard.check("Dạ mẫu Marcello M602 (590k) rất hợp ạ.", [M602], ["balo laptop"])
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


# -- P0.6-2 promises V-Cute cannot keep ---------------------------------------------------------------------
from app.rag.answer_guard import promises  # noqa: E402


@pytest.mark.parametrize("text,kinds", [
    ("Dạ em gửi ảnh cho anh/chị xem nha", ["photo"]),
    ("Em gửi thêm hình thật cho anh/chị nè", ["photo"]),
    ("Em chup hinh gui anh/chi nha", ["photo"]),  # no diacritics
    ("Em sẽ giảm giá cho anh/chị 10% nha", ["discount"]),
    ("Em báo giá tốt cho anh/chị nha", ["discount"]),
    ("Bên em đang có khuyến mãi tặng kèm túi ạ", ["discount"]),
    ("Em chốt đơn cho anh/chị luôn nha", ["order"]),
    ("Dạ em đặt giúp anh/chị 1 cái nha", ["order"]),
    ("Em giữ hàng cho anh/chị tới mai nha", ["order"]),
    ("Em gọi điện cho anh/chị tư vấn kỹ hơn nhé", ["call"]),
    ("Mẫu này bên em còn hàng ạ", ["stock"]),
    ("Shop giao hàng toàn quốc, 2-3 ngày là nhận ạ", ["shipping"]),
    ("Em gửi ảnh và giảm giá luôn cho anh/chị nha", ["photo", "discount"]),
])
def test_promises_are_caught(text, kinds):
    assert promises(text) == kinds
    report = AnswerGuard().check(text, [UZO])
    assert not report.ok and "promise" in report.kinds


@pytest.mark.parametrize("text", [
    "Dạ hiện em chưa gửi được ảnh ạ, anh/chị xem ảnh ở link sản phẩm nha",
    "Em không giảm giá được ạ",
    "Dạ em chưa có thông tin khuyến mãi ạ",
    "Em không kiểm tra được còn hàng hay không ạ",
    'Anh/chị nhắn "gặp nhân viên" để nhân viên gửi ảnh thật và báo còn hàng nha',
    "Em gửi anh/chị link để xem ảnh nha",  # "gửi link", not a photo
    "Dạ em gửi anh/chị mẫu này nha",  # "anh" is not "ảnh"
    "Vali có sẵn ngăn laptop và 4 bánh xe",
])
def test_honest_answers_pass(text):
    assert promises(text) == []


def test_shop_info_allows_what_it_states():
    shop = "Giao hàng toàn quốc. Miễn phí vận chuyển cho đơn từ 500.000đ."
    assert promises("Bên em miễn phí vận chuyển ạ", shop) == []
    assert promises("Shop giao hàng toàn quốc ạ", shop) == []
    assert promises("Em giảm giá cho anh/chị nha", shop) == ["discount"]
    assert AnswerGuard(shop_info=shop).check("Shop giao hàng toàn quốc ạ", [UZO]).ok


def test_promise_note_and_handoff_template():
    report = AnswerGuard().check("Em gửi ảnh cho anh/chị nha", [UZO])
    assert "hứa việc V-Cute không làm được (gửi ảnh, hình)" in correction_note(report)
    assert '"gặp nhân viên"' in correction_note(report)
    text = safe_answer([UZO], "anh/chị", handoff=True)
    assert text.split("\n")[0] == 'Dạ phần này em chưa hỗ trợ được ạ, anh/chị nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.'
    assert text.split("\n")[1] == "Em gửi anh/chị các mẫu phù hợp ạ:"
    assert safe_answer([], "bạn", handoff=True).startswith("Dạ phần này em chưa hỗ trợ được ạ, bạn nhắn")


def test_word_limit_130():
    ok = "Dạ " + "mẫu UZO 790k nhẹ " * 30  # 121 words
    assert guard.check(ok, [UZO]).ok
    long = "Dạ " + "mẫu UZO 790k nhẹ " * 35  # 141 words
    report = guard.check(long, [UZO])
    assert report.kinds == ["length"] and report.words == 141
    assert "quá 130 từ" in correction_note(report)


def test_invented_warranty_is_caught():  # P0.6-6: "bảo hành 12 tháng" on a catalog without warranty data
    report = guard.check("Dạ shop mình bảo hành vali 12 tháng nha.", [UZO], ["bảo hành bao lâu"])
    assert report.kinds == ["warranty"] and report.bad_warranty == [12]
    assert "bảo hành" in correction_note(report)


def test_warranty_from_the_data_passes():
    tk = RetrievedProduct(id="HP_TVK1806", name="Vali nhựa PP Travelking 1806", score=0.9,
                          document="Tên sản phẩm: Vali nhựa PP Travelking 1806\nBảo hành: 10 năm", metadata={})
    pp = RetrievedProduct(id="HP_HP-668", name="Vali nhựa Hùng Phát PP 668", score=0.8,
                          document="Tên sản phẩm: Vali nhựa Hùng Phát PP 668\nBảo hành: 2 năm – 1 đổi 1 nếu vỡ", metadata={})
    kid = RetrievedProduct(id="HP_PIKA-P689", name="Balo chống gù Pika P689", score=0.7,
                           document="Tên sản phẩm: Balo chống gù Pika P689\nBảo hành: 12 Tháng", metadata={})
    ok = "Dạ 1806 bảo hành 10 năm, 668 bảo hành 2 năm (1 đổi 1 nếu vỡ), balo P689 bảo hành 1 năm ạ."
    assert guard.check(ok, [tk, pp, kid]).ok
    assert guard.check("Dạ 1806 được bảo hành tới 5 năm ạ.", [tk, pp]).bad_warranty == [60]
    assert AnswerGuard(shop_info="Bảo hành chung: 3 năm").check("Dạ bảo hành 3 năm ạ.", [UZO]).ok
    assert guard.check("Dạ vali 20 inch hợp chuyến 3 ngày, bảo hành thì em chưa có thông tin ạ.", [UZO]).ok


from app.rag.answer_guard import offer_staff, staff_requests  # noqa: E402


@pytest.mark.parametrize("question,kinds", [
    ("vali UZO 6101 20 inch giảm giá được không shop?", ["discount", "price"]),
    ("vali 20 inch giá bao nhiêu vậy shop?", ["price"]),
    ("gia đình mình đi 2 tuần", []),
    ("gửi ảnh vali 2103 cho mình xem với", ["photo"]),
    ("gui hinh that cho minh", ["photo"]),
    ("đặt giúp mình 1 cái vali Pika", ["order"]),
    ("còn hàng vali Uzo 225 size 28 không shop?", ["stock"]),
    ("ship về Đà Nẵng mất mấy ngày?", ["shipping"]),
    ("Shop ở đâu vậy? Cho mình địa chỉ", ["contact"]),
    ("vali 20 inch nào nhẹ nhất", []),
    ("gửi anh xem mẫu nào bền nhé", []),  # "anh" = you, not a photo
    ("còn size lớn hơn của mẫu đó không?", []),
])
def test_staff_requests(question, kinds):
    assert staff_requests(question) == kinds


def test_offer_staff():
    q = "vali UZO giảm giá được không shop?"
    assert offer_staff("Dạ mẫu này 790.000đ ạ.", q, "anh/chị") == (
        'Dạ mẫu này 790.000đ ạ.\nPhần này anh/chị nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.')
    kept = 'Dạ giảm giá thì anh/chị nhắn "gặp nhân viên" giúp em nha.'
    assert offer_staff(kept, q, "anh/chị") == kept
    assert offer_staff("Dạ UZO nhẹ nhất ạ.", "vali nào nhẹ nhất", "chị") == "Dạ UZO nhẹ nhất ạ."
    # price: fine when the answer has one, else (no prices in the catalog) a hand-over for the price
    assert offer_staff("Dạ UZO 20 inch 790.000đ ạ.", "UZO giá bao nhiêu", "chị") == "Dạ UZO 20 inch 790.000đ ạ."
    assert offer_staff("Dạ có Uzo 225 ạ.", "Uzo 225 giá bao nhiêu", "chị").endswith(
        'Giá thì chị nhắn "gặp nhân viên" để nhân viên báo giá giúp mình nha.')
    # with shop information, shipping / address questions are answered from it
    assert offer_staff("Dạ shop ở 12 Lê Lợi ạ.", "shop ở đâu", "chị", shop_info="Địa chỉ: 12 Lê Lợi") == "Dạ shop ở 12 Lê Lợi ạ."


@pytest.mark.parametrize("answer,found", [
    ("Dạ shop ở Số 123 Đường ABC, Quận XYZ, Hà Nội ạ.", ["so 123 duong"]),
    ("Dạ cửa hàng ở đường Lê Lợi, quận 1 ạ.", ["duong le loi, quan"]),
    ("Dạ đi xa 2 tuần thì nếu anh/chị quan tâm, em gợi ý 28 inch ạ.", []),
    ("Dạ anh/chị gọi hotline 0912 345 678 nha.", ["0912 345 678"]),
    ("Dạ email shop là cskh@hungphat.vn ạ.", ["cskh@hungphat.vn"]),
    ("Dạ vali 20 inch giá 1.190.000đ, nặng 3.0 kg ạ.", []),
    ("Dạ em chưa có thông tin địa chỉ, anh/chị nhắn \"gặp nhân viên\" nha.", []),
    ("Dạ mã HP_TVK8090 size 28 inch ạ.", []),
])
def test_invented_contact(answer, found):  # P0.6-6: "Số 123 Đường ABC, Quận XYZ"
    from app.rag.answer_guard import invented_contact
    assert invented_contact(answer) == found


def test_contact_from_shop_info_passes():
    info = "Địa chỉ: Số 12 Đường Lê Lợi, Quận 1. Hotline: 0912.345.678"
    g = AnswerGuard(shop_info=info)
    assert g.check("Dạ shop ở số 12 đường Lê Lợi, quận 1 ạ, hotline 0912 345 678.", [UZO]).ok
    report = guard.check("Dạ shop ở Số 123 Đường ABC ạ.", [UZO])
    assert report.kinds == ["contact"] and "gặp nhân viên" in correction_note(report)


def test_add_link_when_asked():  # P0.6-6: "Cho mình link vali UZO 20 inch" answered without a link
    from app.rag.answer_guard import add_link
    text = "Dạ vali UZO 6101 size 20 inch – 790.000đ ạ."
    assert add_link(text, "Cho mình link vali UZO 20 inch", [UZO]) == (
        text + "\nLink: https://hungphat.example/san-pham/vali-uzo-6101-20")
    assert add_link(text, "vali UZO 20 inch", [UZO]) == text  # no link asked for
    linked = "Dạ link đây ạ: https://x.vn/a"
    assert add_link(linked, "cho link", [UZO]) == linked
    assert add_link(text, "cho link", [M602]) == text  # no link in the data
    assert ("promise", ["call"]) == ("promise", __import__("app.rag.answer_guard", fromlist=["promises"]).promises(
        "Em xin gửi địa chỉ cụ thể qua tin nhắn nha."))


def test_product_named_without_price_is_soft():  # P0.6-6: "S118 rất hợp" without 320.000đ
    report = guard.check("Dạ UZO 6101 siêu nhẹ, màu xinh ạ.", [UZO, M602])
    assert report.kinds == ["noprice"] and report.unpriced == ["6101"]
    assert "thiếu giá của mẫu 6101" in correction_note(report)
    assert guard.check("Dạ UZO 6101 size 20 inch chỉ 790k ạ.", [UZO, M602]).ok
    unpriced = RetrievedProduct(id="HP_UZO-225", name="Vali nhựa Uzo 225", score=0.9,
                                document="Tên sản phẩm: Vali nhựa Uzo 225\nGiá: liên hệ", metadata={})
    assert guard.check("Dạ Uzo 225 nặng 2.7 kg ạ.", [unpriced]).ok  # the real catalog has no prices
