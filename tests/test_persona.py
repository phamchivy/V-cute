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
