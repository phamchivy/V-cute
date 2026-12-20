"""P1-1: conversation state. One test per context bug of the Phase F transcript, then referents and persistence."""
import pytest

from app.core import conversation as cv
from app.core.conversation import ConversationState, find_reference, mentioned, record_shown, update
from app.core.state_store import StateStore
from app.rag.retriever import RetrievedProduct

T0 = 1_766_000_000.0


def run(state, *texts, t=T0):
    out = None
    for i, text in enumerate(texts):
        out = update(state, text, now=t + i)
    return out


def shown(state, *names):
    record_shown(state, [(f"id-{n.split()[-1]}", n) for n in names])


# -- Phase F bugs ---------------------------------------------------------------------------------------------
def test_colour_does_not_stick_to_unrelated_turns():
    """'có màu hồng không' then 'shop ở đâu vậy': the bot repeated 'shop chưa có vali màu hồng' for 5 turns."""
    s = ConversationState()
    run(s, "vali 20 inch giá bao nhiêu")
    shown(s, "Vali nhựa Hùng Phát 2100", "Vali nhựa TravelKing 8088")
    turn = update(s, "có màu hồng không", now=T0 + 10)
    assert turn.constraints.colors == ("hong",) and turn.followup
    turn = update(s, "shop ở đâu vậy", now=T0 + 20)
    assert turn.constraints.colors == () and "colors" not in s.profile
    turn = update(s, "ship về Hà Nội mất mấy ngày", now=T0 + 30)
    assert turn.constraints.colors == () and turn.constraints.size_inch == 20  # the need itself is kept


def test_colour_is_a_preference_not_a_filter_on_follow_ups():
    """'Mình cần vali du lịch màu hồng cơ' → 'Mình sợ nó bị vỡ…': no hard colour filter, no repeated 'chưa có'."""
    s = ConversationState()
    run(s, "Mình cần vali size nhỏ")
    shown(s, "Vali vải TravelKing 066", "Vali nhựa TravelKing 8091")
    update(s, "Mình cần vali du lịch màu hồng cơ", now=T0 + 5)
    turn = update(s, "Mình sợ nó bị vỡ lúc di chuyển ở sân bay ý ><", now=T0 + 6)
    assert turn.constraints.colors == ()
    assert "chong vo" in s.profile["priorities"]
    note = cv.state_note(s, turn)
    assert "Khách thích màu hồng" in note and "không nhắc lại" in note


def test_new_trip_length_replaces_the_old_size():
    """'vali vải 28in' → 'đi du lịch 1 tuần nên mua size nào': Phase F answered 28 inch."""
    s = ConversationState()
    run(s, "vali vải 28in")
    turn = update(s, "đi du lịch 1 tuần nên mua size nào", now=T0 + 5)
    c = turn.constraints
    assert c.size_inch is None and c.trip_sizes == (24.0,) and s.profile["trip_days"] == 7
    assert c.category == "vali" and turn.asks_size


def test_unclear_answer_keeps_the_topic():
    """'T chưa bt' (after vali size 18 and 'Có màu gì ạ?') switched to balo in Phase F."""
    s = ConversationState()
    run(s, "Mình cần vali size nhỏ", "Mình cần size 18", "Có màu gì ạ?")
    turn = update(s, "T chưa bt", now=T0 + 10)
    assert s.topic == "vali" and turn.constraints.category == "vali" and turn.constraints.size_inch == 18
    assert not turn.topic_changed


def test_referent_cai_do_is_the_main_pick():
    """'vali nhựa 24 inch loại nào nhẹ nhất' → 3 products → 'cái đó bảo hành bao lâu?' ignored 620."""
    s = ConversationState()
    run(s, "vali nhựa 24 inch loại nào nhẹ nhất")
    shown(s, "Vali nhựa Hùng Phát 620", "Vali nhựa Uzo 225", "Vali nhựa Hùng Phát 511")
    turn = update(s, "cái đó bảo hành bao lâu?", now=T0 + 5)
    assert turn.reference.product_id == "id-620" and turn.reference.ambiguous and turn.followup


# -- referents --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("mẫu thứ 2 nặng bao nhiêu", "id-225"),
    ("con đầu tiên có màu gì", "id-620"),
    ("cái cuối thì sao", "id-511"),
    ("con 511 có khóa TSA không", "id-511"),
    ("mẫu vừa rồi bảo hành mấy năm", "id-620"),
])
def test_referents(text, expected):
    s = ConversationState()
    shown(s, "Vali nhựa Hùng Phát 620", "Vali nhựa Uzo 225", "Vali nhựa Hùng Phát 511")
    assert find_reference(text, s).product_id == expected


def test_focus_wins_over_the_list():
    s = ConversationState()
    shown(s, "Vali nhựa Hùng Phát 620", "Vali nhựa Uzo 225")
    s.focus, s.focus_name = "id-225", "Vali nhựa Uzo 225"
    assert find_reference("cái đó giá sao", s).product_id == "id-225"


@pytest.mark.parametrize("text, codes", [
    ("vali vải 022 có khung nhôm không", ("022",)),
    ("so sánh 620 với 2103", ("620", "2103")),
    ("balo M602 có ngăn laptop không", ("m602",)),
])
def test_model_numbers_are_referents(text, codes):
    ref = find_reference(text, ConversationState())
    assert ref.kind == "code" and ref.codes == codes and ref.product_id == ""


@pytest.mark.parametrize("text", ["vali dưới 500k", "tầm 800 nghìn", "cho con 2 tuổi", "vali 20 inch", "nặng 3 kg"])
def test_no_false_referents(text):
    s = ConversationState()
    shown(s, "Vali nhựa Hùng Phát 620", "Vali nhựa Uzo 225")
    assert find_reference(text, s) is None


def test_mentioned_follows_the_answer_order():
    products = [RetrievedProduct(id=i, name=n, score=1, document="") for i, n in
                (("a", "Vali nhựa Hùng Phát 620 (24 inch)"), ("b", "Vali nhựa Uzo 225"), ("c", "Vali nhựa PP Pika size 18 inch"))]
    text = "Dạ mẫu Uzo 225 nhẹ nè, còn Vali nhựa PP Pika thì rẻ hơn ạ"
    assert mentioned(text, products) == [("b", "Vali nhựa Uzo 225"), ("c", "Vali nhựa PP Pika size 18 inch")]


# -- update rules -----------------------------------------------------------------------------------------------
def test_topic_change_clears_item_slots_and_shown():
    s = ConversationState()
    run(s, "vali nhựa 20 inch dưới 1 triệu")
    shown(s, "Vali nhựa Hùng Phát 620")
    turn = update(s, "bạn ơi có balo laptop không", now=T0 + 5)
    assert turn.topic_changed and s.topic == "balo" and s.shown == [] and s.focus == ""
    assert turn.constraints.size_inch is None and turn.constraints.material is None and turn.constraints.price_max is None
    assert turn.constraints.features == ("laptop",)
    turn = update(s, "vali 20 inch", now=T0 + 6)
    assert turn.constraints.features == () and turn.constraints.category == "vali"


def test_profile_slots_survive_a_topic_change():
    s = ConversationState()
    run(s, "chị muốn mua vali cho con gái đi du lịch 3 ngày", "có balo không")
    assert s.profile["user"] == "tre em" and s.profile["purpose"] == "du lich" and s.profile["trip_days"] == 3


def test_new_value_replaces_old_one():
    s = ConversationState()
    run(s, "vali 20 inch", "thôi lấy 24 inch")
    assert s.profile["size"] == 24
    turn = update(s, "vali vải", now=T0 + 9)
    assert turn.constraints.material == "vai" and turn.constraints.size_inch == 24


def test_slot_can_be_dropped_and_state_reset():
    s = ConversationState()
    run(s, "vali 20 inch màu đen")
    update(s, "màu nào cũng được", now=T0 + 3)
    assert "colors" not in s.profile and s.profile["size"] == 20
    turn = update(s, "tìm lại từ đầu giúp mình", now=T0 + 4)
    assert turn.reset and s.profile == {} and s.topic == ""


def test_light_sort_is_one_off():
    s = ConversationState()
    run(s, "vali 20 inch")
    shown(s, "Vali vải Hùng Phát 015", "Vali nhựa Hùng Phát 620")
    turn = update(s, "loại nhẹ", now=T0 + 2)
    assert turn.constraints.sort == "weight_asc"
    turn = update(s, "con 620 nặng mấy kg", now=T0 + 3)  # direct follow-up: kept
    assert turn.constraints.sort == "weight_asc"
    turn = update(s, "shop có giao tỉnh không", now=T0 + 4)
    assert turn.constraints.sort is None


def test_session_restarts_after_a_long_gap():
    s = ConversationState()
    update(s, "xin chào", now=T0)
    assert s.first_turn_of_session
    update(s, "vali 20 inch", now=T0 + 60)
    assert not s.first_turn_of_session
    update(s, "hello", now=T0 + 60 + cv.SESSION_GAP_S + 1)
    assert s.first_turn_of_session


def test_state_round_trips_through_sqlite(tmp_path):
    store = StateStore(tmp_path / "s.db")
    s = ConversationState()
    run(s, "vali vải 24 inch màu xanh")
    shown(s, "Vali vải TravelKing 066")
    store.save_state("u1", s.to_dict())
    back = ConversationState.from_dict(store.get_state("u1"))
    assert back == s and store.get_state("u2") == {}
    store.reset_state("u1")
    assert store.get_state("u1") == {}
    store.close()


def test_comparing_two_materials_does_not_choose_one():
    s = ConversationState()
    run(s, "oke thế nếu phải lựa chọn khung nhôm vs vali vải thì tôi cần chọn cái nào tại sao")
    assert "material" not in s.profile
    run(s, "vali khung nhôm có gì tốt")
    assert s.profile["material"] == "nhom"
