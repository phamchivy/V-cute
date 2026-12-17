import json

import pytest

from app.data.schema import Product, load_products, parse_price


def test_fixture_loads(products):
    assert 18 <= len(products) <= 25
    assert len({p.id for p in products}) == len(products)
    categories = {p.category for p in products}
    assert {"Vali nhựa", "Vali vải", "Balo", "Túi du lịch", "Túi xách"} <= categories
    sizes = {p.size for p in products if p.category.startswith("Vali")}
    assert {"20 inch", "24 inch", "28 inch"} <= sizes
    for p in products:
        assert p.name and p.price and p.price > 0 and p.url and p.features and p.colors and p.material


def test_document_text():
    p = Product(id="X1", name="Vali nhựa X 20 inch", category="Vali nhựa", size="20 inch", price=1190000,
                colors=["Đen", "Hồng"], features=["Khóa TSA"], url="https://hungphat.example/x")
    doc = p.to_document()
    assert "Tên sản phẩm: Vali nhựa X 20 inch" in doc
    assert "Giá: 1.190.000đ" in doc
    assert "Màu sắc: Đen, Hồng" in doc
    assert "Khóa TSA" in doc
    assert "vali nhua x 20 inch" in p.embedding_text().lower()
    assert Product(id="X2", name="n").price_text() == "liên hệ"


def test_metadata_is_flat():
    meta = Product(id="X1", name="n", colors=["a", "b"]).to_metadata()
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())
    assert "price" not in meta  # None is not allowed in Chroma metadata


@pytest.mark.parametrize("raw,expected", [
    ("1.290.000đ", 1290000), ("1,290,000 VND", 1290000), (590000, 590000), ("Liên hệ", None), ("", None), (None, None),
])
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


def test_crawler_raw_json(tmp_path):
    item = {
        "product_info": {"id": "HP1", "name": "Vali A", "brand": "Hùng Phát", "category": "Vali nhựa", "subcategory": ""},
        "specifications": {"material": "ABS", "color_options": ["Đen"], "features": ["Khóa TSA"], "warranty": ""},
        "variants": [{"size": "20 inch", "dimensions": "", "weight": "", "capacity": "", "price": "990.000đ"},
                     {"size": "24 inch", "dimensions": "", "weight": "", "capacity": "", "price": ""}],
        "images": {}, "metadata": {"crawled_date": "", "source_url": "https://x", "description": "d"},
    }
    path = tmp_path / "all_products.json"
    path.write_text(json.dumps([item], ensure_ascii=False), encoding="utf-8")
    out = load_products(path)
    assert [p.id for p in out] == ["HP1_V1", "HP1_V2"]
    assert out[0].name == "Vali A (20 inch)" and out[0].price == 990000 and out[1].price is None
    assert out[0].colors == ["Đen"] and out[0].url == "https://x"


def test_crawler_csv(tmp_path):
    path = tmp_path / "products_summary.csv"
    path.write_text(
        "ID,Name,Category,Subcategory,Material,Size,Dimensions,Weight,Capacity,Features,Source URL\n"
        "HP1,Vali A (20 inch),Vali nhựa,,ABS,20 inch,,,,Khóa TSA|Bánh xe 360,https://x\n",
        encoding="utf-8",
    )
    (p,) = load_products(path)
    assert p.features == ["Khóa TSA", "Bánh xe 360"] and p.size == "20 inch"


def test_duplicate_ids_rejected(tmp_path):
    path = tmp_path / "dup.json"
    path.write_text(json.dumps([{"id": "A", "name": "x"}, {"id": "A", "name": "y"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_products(path)


def test_metadata_round_trip_and_filter_fields(products):
    for p in products:
        meta = p.to_metadata()
        assert Product.from_metadata(meta).model_dump(exclude={"family"}) == p.model_dump(exclude={"family"})
    meta = next(p for p in products if p.id == "HP-2103-20").to_metadata()
    assert meta["family"] == "HP-2103" and meta["family_name"] == "Vali nhựa Hùng Phát 2103"
    assert meta["size_inch"] == 20 and meta["weight_kg"] == 3.0 and meta["price"] == 1190000
    assert meta["category_group"] == "vali" and meta["materials"] == "abs|nhua|pc"
    assert meta["colors"] == "Xanh navy|Hồng pastel|Xám bạc" and "tsa" in meta["feature_keys"].split("|")
    balo = next(p for p in products if p.id == "MC-M602").to_metadata()
    assert "size_inch" not in balo and balo["family"] == "MC-M602" and "laptop" in balo["feature_keys"]
