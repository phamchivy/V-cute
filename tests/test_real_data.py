"""H-3: the real crawl of hungphat-jsc.com (tests/fixtures/real_sample.json, 10 products in the crawler's raw format)."""
from pathlib import Path

import pytest

from app.data import attributes as attr
from app.data.schema import load_products, normalize_size
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.prompt_builder import UNPRICED_NOTE, search_note
from app.rag.query_parser import parse

REAL = Path(__file__).parent / "fixtures" / "real_sample.json"


@pytest.fixture(scope="module")
def real():
    return {p.id: p for p in load_products(REAL)}


def test_variants_names_and_sizes(real):
    uzo = [real[f"HP_UZO-225_V{i}"] for i in (1, 2, 3)]
    assert [p.size for p in uzo] == ["20 inch", "24 inch", "28 inch"]
    assert uzo[0].name == "Vali nhựa Uzo 225 (20 inch)" and uzo[0].family_id() == "HP_UZO-225"
    assert (uzo[0].dimensions, uzo[0].weight, uzo[0].capacity, uzo[0].load, uzo[0].warranty) == (
        "50x35x22cm", "2.7kg", "34L", "7-10kg", "2 năm")
    assert uzo[0].weight_kg() == 2.7 and uzo[0].price is None and uzo[0].price_text() == "liên hệ"
    # the site writes sizes as 20’’, a bare 24, or 32: all normalised
    assert [real[f"HP_HP-208_V{i}"].size_inch() for i in (1, 2, 3)] == [20.0, 24.0, 28.0]
    assert [real[f"HP_HP-626_V{i}"].size_inch() for i in (1, 2, 3, 4)] == [20.0, 24.0, 28.0, 32.0]


@pytest.mark.parametrize("raw,expected", [
    ("20’’", "20 inch"), ("24 icnh", "24 inch"), ("28", "28 inch"), ("20 inch", "20 inch"), ("", ""), ("Size M", "Size M"),
])
def test_normalize_size(raw, expected):
    assert normalize_size(raw) == expected


def test_categories_from_the_site_breadcrumb(real):
    uzo = real["HP_UZO-225_V1"]
    assert (uzo.category, uzo.subcategory, uzo.category_group()) == ("Vali nhựa ABS", "Vali Nhựa", "vali")
    assert uzo.material_groups() == {"nhua", "abs"}
    # "Balo - Túi" names two groups: the product name decides
    assert real["HP_MARCELLO-T100"].category_group() == "tui"
    assert real["HP_MARCELLO-L100"].category_group() == "tui"
    assert real["HP_MARCELLO-M106"].category_group() == "balo"
    # accessories are not suitcases
    wheel = next(p for p in real.values() if p.name == "Bánh xe vali")
    assert wheel.category_group() == "phukien"


def test_materials(real):
    pp = real["HP_TVK1806_V1"]  # "PP ( Polyester)" on a plastic suitcase
    assert pp.material_groups() == {"nhua", "pp"}
    assert real["HP_HP-891_V1"].material_groups() == {"vai"}
    assert "nhom" in real["HP_TVK8093_V1"].material_groups()
    from app.data.schema import Product

    framed = Product(id="x", name="Vali Khung Nhôm TravelKing 8003", category="Vali Nhựa", material="PC (Polycarbonate)")
    assert framed.material_groups() == {"nhua", "pc", "nhom"}
    assert real["HP_HP-626_V1"].material_groups() == {"nhua", "abs", "pc"}


def test_colours_and_features_are_vietnamese(real):
    m106 = real["HP_MARCELLO-M106"]
    assert m106.colors == ["Đen", "hồng phấn", "đỏ đô", "xanh ngọc"]
    assert attr.any_color_matches(["hong"], m106.colors) and attr.any_color_matches(["do"], m106.colors)
    assert real["HP_UZO-225_V1"].features[0] == "Chất liệu ABS siêu nhẹ, bền bỉ"


def test_document_has_the_new_fields(real):
    doc = real["HP_UZO-225_V1"].to_document()
    assert "Dung tích: 34L" in doc and "Sức chứa: 7-10kg" in doc and "Bảo hành: 2 năm" in doc and "Giá: liên hệ" in doc


def test_weight_in_grams():
    assert attr.weight_kg("±760gram") == 0.76 and attr.weight_kg("±650gr") == 0.65 and attr.weight_kg("0.68kg") == 0.68
    assert attr.weight_kg("2.kg") == 2.0


@pytest.fixture
def real_index(tmp_path, fake_embedder):
    from pipelines.ingest import build_index

    path = tmp_path / "chroma"
    build_index(load_products(REAL), fake_embedder, path, "real")
    retriever = FilteredRetriever(path, "real", fake_embedder)
    retriever.warmup()
    return retriever


def test_price_questions_on_an_unpriced_catalog(real_index):
    c = parse("vali nhựa dưới 1 triệu")
    result = real_index.retrieve("vali nhựa dưới 1 triệu", 6, c)
    assert result.unpriced and not result.relaxed  # no "shop has nothing under 1 triệu"
    assert result.products and all(p.metadata["category"] == "vali" for p in result.products)
    note = search_note(result)
    assert UNPRICED_NOTE in note and "KHÔNG có sản phẩm nào" not in note
    cheapest = real_index.retrieve("balo rẻ nhất", 6, parse("balo rẻ nhất"))
    assert cheapest.unpriced and cheapest.constraints.sort is None


def test_filters_on_the_real_sample(real_index):
    vali = real_index.retrieve("vali 24 inch", 6, parse("vali 24 inch"))
    assert not vali.unpriced and vali.complete
    assert all(p.metadata["category"] == "vali" for p in vali.products)  # no wheels
    assert {p.metadata["family"] for p in vali.products} >= {"HP_UZO-225", "HP_TVK1806", "HP_HP-891"}
    fabric = real_index.retrieve("vali vải", 6, parse("vali vải 20 inch"))
    assert [p.metadata["family"] for p in fabric.products] == ["HP_HP-891"]  # the PP "Polyester" one is plastic
    alu = real_index.retrieve("vali khung nhôm", 6, parse("vali khung nhôm"))
    assert [p.metadata["family"] for p in alu.products] == ["HP_TVK8093"]
    parts = real_index.retrieve("phụ kiện vali", 6, parse("phụ kiện vali"))
    assert [p.name for p in parts.products] == ["Bánh xe vali"]
