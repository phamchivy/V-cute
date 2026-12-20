"""P1-0: shop identity, shop information as the source of truth, catalog hygiene (Phase F findings)."""
import pytest

from app.data.hygiene import canonical_material, canonical_name, clean_product
from app.data.schema import Product
from app.rag.answer_guard import AnswerGuard
from app.rag.persona import tidy
from app.rag.prompt_builder import PromptBuilder, load_shop_info
from app.rag.shop_facts import ShopFacts, service_claims

SHOP = load_shop_info("config/shop_info.md")
FACTS = ShopFacts.parse(SHOP)


# -- catalog hygiene -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw, clean", [
    ("Vali Khung Nhôm Travelking 8002 (20 inch)", "Vali khung nhôm TravelKing 8002 (20 inch)"),
    ("Vali nhựa Travelking PP 866 (20 inch)", "Vali nhựa PP TravelKing 866 (20 inch)"),
    ("Vali nhựa Hùng Phát PP 668", "Vali nhựa PP Hùng Phát 668"),
    ("Vali Nhôm Nguyên Khối Travelking 1805", "Vali nhôm nguyên khối TravelKing 1805"),
    ("Vali Trẻ Em Hùng Phát 666", "Vali trẻ em Hùng Phát 666"),
    ("Tay Kéo Vali", "Tay kéo vali"),
    ("Vali nhựa PP Pika size 18 inch", "Vali nhựa PP Pika size 18 inch"),
    ("Balo laptop Marcello M602", "Balo laptop Marcello M602"),
])
def test_canonical_name(raw, clean):
    assert canonical_name(raw) == clean


def test_brand_follows_the_name_and_pp_is_plastic():
    p = Product(id="HP_TRAVELKING-883_V1", name="Vali nhựa PP Travelking 883 (20 inch)", category="Vali Nhựa",
                brand="Hùng Phát", material="PP ( Polyester)")
    cleaned, changes = clean_product(p)
    assert cleaned.brand == "TravelKing" and cleaned.material == "PP (Polypropylene)"
    assert {c.field for c in changes} == {"name", "brand", "material"}
    # a fabric suitcase keeps its polyester
    assert canonical_material("Vải PE ( Polyester)", "Vali vải Hùng Phát 891", "Vali Vải") == "Vải PE (Polyester)"


@pytest.mark.parametrize("name, category, material, label", [
    ("Vali vải Hùng Phát 022", "Vali Vải", "Polyester – EVA", "vali vải (không phải vali nhựa, không có khung nhôm)"),
    ("Vali khung nhôm TravelKing 805", "Vali KN nhựa PC", "PC (Polycarbonate)", "vali khung nhôm (viền khung bằng nhôm, vỏ nhựa PC)"),
    ("Vali nhôm nguyên khối TravelKing 8093", "Vali Khung Nhôm", "Nhôm nguyên khối cán mỏng", "vali nhôm nguyên khối (vỏ bằng nhôm)"),
    ("Vali nhựa Hùng Phát 2103", "Vali Nhựa", "ABS + PC", "vali nhựa ABS + PC (không có khung nhôm)"),
    ("Bánh xe vali", "Phụ Kiện Vali", "", "phụ kiện vali (bán lẻ, không phải vali)"),
    ("Balo Marcello M602", "Balo - Túi", "Polyester", ""),
])
def test_kind_label_in_document(name, category, material, label):
    p = Product(id="X", name=name, category=category, material=material)
    assert p.kind_label() == label
    assert (f"Loại: {label}" in p.to_document()) == bool(label)


# -- shop identity -------------------------------------------------------------------------------------------
def test_persona_is_vali_gia_tot_and_shop_info_is_plain_text():
    pb = PromptBuilder("config/prompts", SHOP)
    assert "shop Vali giá tốt" in pb.system_prompt and "chính hãng Hùng Phát" in pb.system_prompt
    shop_part = pb.system_prompt.split("THÔNG TIN CỬA HÀNG (", 1)[1]
    assert "Hotline: 0967 384 740" in shop_part and "**" not in shop_part


def test_welcome_text_names_the_shop():
    from app.core.orchestrator import WELCOME_TEXT

    assert "Vali giá tốt" in WELCOME_TEXT and "V-Cute của Hùng Phát" not in WELCOME_TEXT


def test_shop_facts_are_parsed():
    assert {(2, 2, "gio"), (3, 5, "ngay"), (5, 7, "ngay")} <= FACTS.durations
    assert FACTS.free_ship and FACTS.free_ship_regions == {"ha noi"}
    assert FACTS.payments == {"cod"} and FACTS.address_regions == {"ha noi"}
    assert FACTS.unknown == {"doi tra", "kiem tra hang"} and FACTS.creator == "Phạm Chí Vỹ"


# -- statements about the shop -------------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [
    "Dạ shop ship toàn quốc, khoảng 2-3 ngày là anh/chị nhận được hàng ạ.",  # Phase F
    "Dạ bên em freeship toàn quốc ạ.",
    "Dạ anh/chị chuyển khoản trước giúp em nha.",
    "Dạ shop ở Sài Gòn ạ.",
    "Dạ shop hỗ trợ đổi trả trong 7 ngày ạ.",
    "Dạ anh/chị được kiểm tra hàng trước khi nhận nha.",
    "Dạ hiện tại shop mình chưa có chính sách đổi trả ạ.",  # live check: "(chưa có)" is no information, not "no"
    "Dạ shop chưa hỗ trợ kiểm tra hàng trước khi nhận ạ.",
])
def test_invented_shop_statements_are_flagged(answer):
    assert service_claims(answer, FACTS), answer
    assert "service" in AnswerGuard(shop_info=SHOP).check(answer, []).kinds


@pytest.mark.parametrize("answer", [
    "Dạ trong Hà Nội shop giao khoảng 2 giờ và miễn phí ship ạ, các tỉnh khoảng 3-5 ngày nha.",
    "Dạ TP Hồ Chí Minh thì khoảng 5-7 ngày ạ, anh/chị nhận hàng rồi thanh toán (COD) nha.",
    "Dạ cửa hàng bên em ở Ngõ 5 Hoàng Quốc Việt, Hà Nội ạ, hotline 0967 384 740.",
    "Dạ về đổi trả em chưa có thông tin ạ, anh/chị nhắn \"gặp nhân viên\" giúp em nha.",
    "Dạ sản phẩm bảo hành chính hãng Hùng Phát 2 năm ạ.",
    "Dạ anh/chị có thể gọi hotline 0967 384 740 của shop nha.",
])
def test_true_shop_statements_pass(answer):
    report = AnswerGuard(shop_info=SHOP).check(answer, [])
    assert report.ok, report.problems()


def test_creator_only_when_asked():
    answer = "Dạ V-Cute do anh Phạm Chí Vỹ tạo ra ạ."
    assert service_claims(answer, FACTS, "vali 20 inch")
    assert not service_claims(answer, FACTS, "ai tạo ra bạn vậy?")
    assert not service_claims(answer, FACTS, "Ai là chủ shop thế")


def test_no_shop_info_checks_nothing_here():
    assert service_claims("Dạ ship 2-3 ngày ạ", ShopFacts.parse("")) == []


# -- internal ids ----------------------------------------------------------------------------------------------
def test_internal_ids_are_removed_and_flagged():
    assert tidy("Dạ bên em có bánh xe vali (mã HP_8D7081BC) ạ.") == "Dạ bên em có bánh xe vali ạ."
    assert tidy("Dạ mẫu HP_TVK8090_V1 nhẹ lắm ạ") == "Dạ mẫu nhẹ lắm ạ"
    report = AnswerGuard().check("Dạ mẫu HP_8D7081BC ạ", [])
    assert report.internal_ids == ["HP_8D7081BC"] and "internal_id" in report.kinds
