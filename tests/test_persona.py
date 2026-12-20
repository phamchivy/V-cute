import pytest

from app.rag.persona import address_form, count_emoji, tidy


@pytest.mark.parametrize("texts,expected", [
    (["Shop ơi vali 20 inch giá sao?"], "anh/chị"),
    (["bạn ơi cho mình hỏi vali"], "bạn"),
    (["Bạn tư vấn giúp mình balo laptop"], "bạn"),
    (["shop bạn có vali hồng không"], "bạn"),
    (["mua vali tặng bạn gái"], "anh/chị"),  # a friend, not us
    (["cho bạn mình một cái balo"], "anh/chị"),
    (["vali 24 inch", "bạn ơi còn màu đen không"], "bạn"),  # any earlier turn counts
])
def test_address_form(texts, expected):
    assert address_form(texts) == expected


def test_tidy_removes_teencode_and_interjections():
    raw = "Dạ có nha khách iu~ Hihi, mẫu nì đóa giá mềm lun, đúng hem? Thui chốt zị nha"
    assert tidy(raw) == "Dạ có nha anh/chị, mẫu này đó giá mềm luôn, đúng không? Thôi chốt vậy nha"
    assert tidy("Dạ đây nè khách iu ơi", address="bạn") == "Dạ đây nè bạn ơi"
    assert tidy("Dạ chào anh/chị, em là V-CUTE nè ạ. Mẫu này đẹp nè.") == "Dạ chào anh/chị, em là V-Cute ạ. Mẫu này đẹp nè."


def test_tidy_caps_emoji_at_two():
    raw = "Dạ có nha 💕\n🧳 Vali A – 790.000đ\n🎒 Balo B – 590.000đ ✨\nAnh/chị thích mẫu nào ạ? 🥰"
    out = tidy(raw)
    assert count_emoji(out) == 2
    assert out.split("\n")[1] == "🧳 Vali A – 790.000đ" and out.split("\n")[2] == "Balo B – 590.000đ"


def test_tidy_keeps_facts_and_normal_words():
    text = "Dạ vali UZO 6101 size 20 inch giá 790.000đ, màu Hồng đào. Anh/chị cần thêm gì không ạ?"
    assert tidy(text) == text
    assert count_emoji("👩‍💼 ok 👍🏻") == 2  # ZWJ sequence and skin tone count once each


# -- P0.6-1 form of address ------------------------------------------------------------------------------
from app.rag.persona import fix_address, identify_in, self_identification  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    ("anh cần vali 24 inch đi công tác", "anh"),
    ("Chị muốn hỏi balo cho con", "chị"),
    ("Dạ chị đang tìm vali nhẹ", "chị"),
    ("shop tư vấn cho anh với", "anh"),
    ("giúp chị chọn túi đi làm", "chị"),
    ("mình là nữ, cần túi đi làm", "chị"),
    ("tôi là nam, cần balo laptop", "anh"),
    ("anh can vali 20 inch", "anh"),  # no diacritics: "anh" is still unambiguous
    # not an identification
    ("Cho mình link vali UZO 20 inch", ""),
    ("mua vali tặng anh trai mình", ""),
    ("giúp chị gái mình chọn vali", ""),
    ("mình mua tặng chị ấy", ""),
    ("chi can vali 20 inch", ""),  # folded "chi" is "chỉ"/"gì": not trusted
    ("vali này giá bao nhiêu", ""),
])
def test_self_identification(text, expected):
    assert self_identification(text) == expected


def test_address_form_with_identification():
    assert address_form(["Cho mình link vali"]) == "anh/chị"
    assert address_form(["anh cần vali 24 inch"]) == "anh"
    assert address_form(["vali đen còn không"], identified="chị") == "chị"  # stored for this sender
    assert address_form(["mình là nữ", "anh trai mình cần balo"]) == "chị"  # "anh trai" is someone else
    assert address_form(["bạn ơi, anh cần vali"]) == "bạn"  # "bạn" rule from P0.5 wins
    assert identify_in(["anh cần vali", "à mà chị muốn đổi"]) == "chị"  # the latest wins


# answers from the P0.5 eval (docs/reports/P0.5-eval.md) where the customer never said who they are
@pytest.mark.parametrize("qid,answer,expected", [
    ("q10", "Dạ anh, đây là link vali UZO 6101 size 20 inch ạ:\nAnh xem thử rồi cho em biết anh thích màu nào nha?",
     "Dạ anh/chị, đây là link vali UZO 6101 size 20 inch ạ:\nAnh/chị xem thử rồi cho em biết anh/chị thích màu nào nha?"),
    ("q13", "Dạ được nha anh, balo du lịch thay vali cabin là hợp lý lắm ạ. Mang đi 3 ngày thoải mái lắm anh ạ.",
     "Dạ được nha anh/chị, balo du lịch thay vali cabin là hợp lý lắm ạ. Mang đi 3 ngày thoải mái lắm anh/chị ạ."),
    ("q16", "Dạ có anh ơi, túi xách nữ đi làm màu đen bên em có nè. Anh thích túi đeo chéo hay túi xách tay ạ?",
     "Dạ có anh/chị ơi, túi xách nữ đi làm màu đen bên em có nè. Anh/chị thích túi đeo chéo hay túi xách tay ạ?"),
    ("q30", "Dạ anh, vali 24 inch nhẹ nhất là StartUp 505. Ngoài ra em gửi anh thêm hai mẫu nè:",
     "Dạ anh/chị, vali 24 inch nhẹ nhất là StartUp 505. Ngoài ra em gửi anh/chị thêm hai mẫu nè:"),
    ("q32", "Dạ có nha anh, shop em có Túi xách nữ Marcello W12 màu đỏ rượu ạ. Màu này rất hợp anh ạ.",
     "Dạ có nha anh/chị, shop em có Túi xách nữ Marcello W12 màu đỏ rượu ạ. Màu này rất hợp anh/chị ạ."),
    ("q36", "Dạ anh, balo rẻ nhất shop là S118. Anh mua balo cho bé đi học hay anh chị dùng ạ?",
     "Dạ anh/chị, balo rẻ nhất shop là S118. Anh/chị mua balo cho bé đi học hay anh chị dùng ạ?"),
])
def test_fix_address_eval_cases(qid, answer, expected):
    assert fix_address(answer, "anh/chị") == expected


def test_fix_address_leaves_the_rest_alone():
    ok = "Dạ anh/chị xem mẫu này nha. Mua tặng anh trai hay chị gái đều hợp, anh chị em đi chung cũng được ạ."
    assert fix_address(ok, "anh/chị") == ok
    assert fix_address("Dạ anh xem nha", "anh") == "Dạ anh xem nha"  # identified: unchanged
    assert fix_address("Dạ chị xem nha", "bạn") == "Dạ chị xem nha"  # other rule
    named = 'Mẫu Balo Anh Đào và câu "chị ơi" là ví dụ, anh xem nha'
    assert fix_address(named, "anh/chị", ["Balo Anh Đào"]) == 'Mẫu Balo Anh Đào và câu "chị ơi" là ví dụ, anh/chị xem nha'
    assert fix_address("Dạ anh Tuấn bên kho sẽ gọi lại", "anh/chị") == "Dạ anh Tuấn bên kho sẽ gọi lại"  # a name


# -- P0.6-4 template leaks and length ----------------------------------------------------------------------
from app.rag.persona import MAX_WORDS, trim_words, word_count  # noqa: E402


def test_q40_template_leak_is_rewritten():
    q40 = ("Dạ rất tiếc shop em hiện không có vali size 32 inch ạ.\n"
           "Dạ khác yêu cầu của anh/chị ở chỗ size chỉ đến 28 inch thôi ạ. Anh/chị đi mấy ngày ạ?")
    out = tidy(q40)
    assert "khác yêu cầu" not in out
    assert out.split("\n")[1] == "Điểm khác là size chỉ đến 28 inch thôi ạ. Anh/chị đi mấy ngày ạ?"


@pytest.mark.parametrize("raw,expected", [
    ("Mẫu này khác yêu cầu ở chỗ màu đen thôi ạ.", "Điểm khác là màu đen thôi ạ."),
    ("Dạ, sản phẩm này khác với yêu cầu của bạn là không có khóa TSA ạ.", "Điểm khác là không có khóa TSA ạ."),
    ("Theo kết quả tra cứu, shop có 2 mẫu ạ.", "Shop có 2 mẫu ạ."),
    ("Dạ theo kết quả tra cứu toàn bộ kho thì shop có 2 mẫu ạ.", "Dạ shop có 2 mẫu ạ."),
    ("Dạ mẫu này đẹp lắm ạ.\nhttps://hungphat.example/a", "Dạ mẫu này đẹp lắm ạ.\nhttps://hungphat.example/a"),
])
def test_prompt_wording_does_not_reach_the_customer(raw, expected):
    assert tidy(raw) == expected


def test_trim_words_keeps_opening_and_question():
    long = "Dạ chào anh/chị ạ.\n" + "\n".join(f"• Mẫu {i}: " + "rất bền và nhẹ, " * 12 for i in range(4)) + "\nAnh/chị thích mẫu nào ạ?"
    assert word_count(long) > MAX_WORDS
    out = trim_words(long)
    assert word_count(out) <= MAX_WORDS
    assert out.startswith("Dạ chào anh/chị ạ.\n• Mẫu 0") and out.endswith("Anh/chị thích mẫu nào ạ?")
    assert trim_words("Dạ ngắn thôi ạ.") == "Dạ ngắn thôi ạ."
    one = " ".join(["chữ."] * 200)
    assert word_count(trim_words(one)) <= MAX_WORDS


def test_tidy_inch_marks_and_one_link():  # P0.6-6
    from app.rag.persona import tidy
    assert tidy('Dạ Uzo 225 có 3 size: 20", 24", 28" nha.') == "Dạ Uzo 225 có 3 size: 20 inch, 24 inch, 28 inch nha."
    text = ("Dạ!\n• Vali A: 3 size, link: Vali A: https://x.vn/a/\n• Vali B: bền chắc, link: Vali B: https://x.vn/b/\n"
            "• Vali C; link: https://x.vn/c/\nAnh/chị cần size nào ạ?")
    assert tidy(text) == ("Dạ!\n• Vali A: 3 size, link: Vali A: https://x.vn/a/\n• Vali B: bền chắc\n• Vali C\n"
                          "Anh/chị cần size nào ạ?")
    assert tidy("Xem https://a.b/1 và https://a.b/2.") == "Xem https://a.b/1."
    assert tidy('Dạ nhắn "gặp nhân viên" nha.') == 'Dạ nhắn "gặp nhân viên" nha.'


def test_stored_identification_wins_over_ban():
    assert address_form(["Bạn là ai vậy"], identified="chị") == "chị"  # P1-8: no "bạn" after a declared "chị"
