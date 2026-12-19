import pytest

from app.data import attributes as attr
from app.rag.query_parser import QueryConstraints, merge, parse, parse_conversation


@pytest.mark.parametrize("text,expected", [
    # price
    ("Có vali nào dưới 800 nghìn không?", {"category": "vali", "price_max": 800_000}),
    ("vali duoi 800k", {"category": "vali", "price_max": 800_000}),
    ("tầm 1tr5", {"price_max": 1_650_000}),
    ("khoang 1 trieu ruoi", {"price_max": 1_650_000}),
    ("1 triệu rưỡi đổ lại", {"price_max": 1_500_000}),
    ("Mình có 2 triệu", {"price_max": 2_200_000}),
    ("từ 1-2 triệu", {"price_min": 1_000_000, "price_max": 2_000_000}),
    ("từ 1 triệu đến 2 triệu", {"price_min": 1_000_000, "price_max": 2_000_000}),
    ("500k - 1tr", {"price_min": 500_000, "price_max": 1_000_000}),
    ("trên 2 triệu", {"price_min": 2_000_000}),
    ("từ 1 triệu trở lên", {"price_min": 1_000_000}),
    ("rẻ hơn 1 triệu", {"price_max": 1_000_000, "sort": "price_asc"}),
    ("không quá 1.200.000đ", {"price_max": 1_200_000}),
    ("1tr2 thôi", {"price_max": 1_200_000}),
    ("2 củ", {"price_max": 2_200_000}),
    ("mình chọn vali 1 triệu", {"category": "vali", "price_max": 1_100_000}),  # "chọn" is not "hơn"
    ("vali nào rẻ nhất", {"category": "vali", "sort": "price_asc"}),
    ("vali dat nhat", {"category": "vali", "sort": "price_desc"}),
    # size
    ("vali 20 inch", {"category": "vali", "size_inch": 20}),
    ("valy 24in nao nhe nhat", {"category": "vali", "size_inch": 24, "sort": "weight_asc"}),
    ("vậy cái nào nhẹ hơn bạn", {"sort": "weight_asc"}),
    ("size 28", {"size_inch": 28}),
    ('vali 18" có không', {"category": "vali", "size_inch": 18}),
    ("cỡ 24", {"size_inch": 24}),
    ("va li 20", {"category": "vali", "size_inch": 20}),
    ("Balo laptop 15.6 inch chống sốc", {"category": "balo", "features": ("laptop", "chong soc")}),  # laptop size
    ("So sánh vali 2103 size 20 và UZO 6101 size 20", {"category": "vali", "size_inch": 20}),
    ("vali 20 hay 24 inch", {"category": "vali"}),  # two sizes: no hard size filter
    # colour
    ("Vali màu hồng cho con gái", {"category": "vali", "colors": ("hong",)}),
    ("vali mau hong", {"category": "vali", "colors": ("hong",)}),
    ("túi xách màu đen", {"category": "tui", "colors": ("den",)}),
    ("vali xanh navy", {"category": "vali", "colors": ("xanh navy",)}),
    ("vali xanh nuoc bien", {"category": "vali", "colors": ("xanh duong",)}),
    ("màu đỏ đô", {"colors": ("do do",)}),
    ("hong pastel", {"colors": ("hong pastel",)}),
    ("cho xem mau do", {}),  # "mẫu đó" written without diacritics: not red
    ("mẫu đó có không", {}),
    ("đến nơi mất bao lâu", {}),  # "đến" is not "đen"
    ("con bé thích màu be", {"colors": ("be",)}),
    ("có hông shop", {}),  # southern "không", not pink
    # category / material / features
    ("Mình cần vali có khóa TSA để đi Mỹ", {"category": "vali", "features": ("tsa",)}),
    ("vali nhua 28 inch", {"category": "vali", "material": "nhua", "size_inch": 28}),
    ("vali vải 20 inch", {"category": "vali", "material": "vai", "size_inch": 20}),
    ("vali PC siêu bền", {"category": "vali", "material": "pc"}),
    ("Vali nhựa ABS với PC khác nhau thế nào?", {"category": "vali", "material": "nhua"}),
    ("Vali vải hay vali nhựa nhẹ hơn?", {"category": "vali"}),
    ("đi vài ngày cần vali", {"category": "vali"}),  # "vài" is not "vải"
    ("tui can vali di 3 ngay", {"category": "vali", "trip_sizes": (18.0, 20.0), "trip": "ngắn ngày (1-3 ngày)"}),  # "tui" = "tôi"
    ("túi da nữ", {"category": "tui", "material": "da"}),
    ("tui xach cong so dung laptop", {"category": "tui", "features": ("laptop",)}),
    ("Túi kéo có bánh xe", {"category": "tui", "features": ("banh xe",)}),
    ("balo có cổng sạc usb", {"category": "balo", "features": ("usb",)}),
    ("Túi du lịch nào gắn được lên vali?", {}),  # two categories: no hard filter
    # nothing to filter
    ("Xin chào", {}),
    ("Ship về Hà Nội mất mấy ngày?", {}),
])
def test_parse(text, expected):
    assert parse(text).as_dict() == expected


def test_size_cmp_only_without_size():
    assert parse("còn size lớn hơn của mẫu đó không?").size_cmp == "larger"
    assert parse("có cái nhỏ hơn không").size_cmp == "smaller"
    assert parse("vali 24 inch lớn hơn không").size_cmp is None


def test_describe():
    c = parse("vali nhựa 24 inch màu hồng có khóa TSA dưới 1,5 triệu")
    assert c.describe() == "vali nhựa, size 24 inch, màu hồng, có khóa TSA, giá dưới 1.500.000đ"
    assert QueryConstraints(price_min=1_000_000, price_max=2_000_000).describe() == "giá từ 1.000.000đ đến 2.000.000đ"
    assert QueryConstraints().describe() == "" and QueryConstraints().is_empty()


def test_follow_up_inherits_previous_question():
    c = parse_conversation("mẫu rẻ nhất trong đó là mẫu nào?", ["Tư vấn vali 24 inch"])
    assert c.as_dict() == {"category": "vali", "size_inch": 24, "sort": "price_asc"}
    c = parse_conversation("còn màu đen không?", ["vali 20 inch dưới 1 triệu"])
    assert c.as_dict() == {"category": "vali", "size_inch": 20, "colors": ("den",), "price_max": 1_000_000}


def test_follow_up_larger_size_drops_the_size():
    c = parse_conversation("còn size lớn hơn của mẫu đó không?", ["vali vải 20 inch"])
    assert c.as_dict() == {"category": "vali", "material": "vai", "size_cmp": "larger"}


def test_follow_up_chain_of_two_turns():
    c = parse_conversation("giá bao nhiêu vậy?", ["Mình cần balo laptop", "cái đó có cổng sạc USB không?"])
    assert c.category == "balo" and set(c.features) == {"laptop", "usb"}


def test_new_category_starts_a_new_topic():
    c = parse_conversation("có balo laptop không", ["vali 24 inch màu hồng dưới 1 triệu"])
    assert c.as_dict() == {"category": "balo", "features": ("laptop",)}
    assert merge(parse("túi xách"), parse("vali 20 inch")).as_dict() == {"category": "tui"}


@pytest.mark.parametrize("query,product,ok", [
    ("hong", "Hồng pastel", True), ("hong", "Hồng đào", True), ("hong", "Xanh dương", False),
    ("xanh", "Xanh navy", True), ("xanh navy", "Xanh than", True), ("kem", "Trắng kem", True),
    ("do", "Đỏ đô", True), ("do", "Đen", False), ("xam", "Xám bạc", True),
])
def test_color_matching(query, product, ok):
    assert attr.any_color_matches([query], [product]) is ok


def test_product_attributes():
    assert attr.size_inch("20 inch") == 20 and attr.size_inch("Laptop 15.6 inch") is None
    assert attr.weight_kg("2.6 kg") == 2.6 and attr.weight_kg("800 g") == 0.8
    assert attr.family_id("HP-2103-20", 20) == "HP-2103" and attr.family_id("HP1_V2", None) == "HP1"
    assert attr.family_id("MC-M602", None) == "MC-M602"
    assert attr.family_name("Vali nhựa UZO 6101 size 20 inch") == "Vali nhựa UZO 6101"
    assert attr.family_name("Vali A (20 inch)") == "Vali A"
    assert attr.material_groups("Vali nhựa", "Nhựa ABS + PC") == {"nhua", "abs", "pc"}
    assert attr.category_group("Túi du lịch") == "tui" and attr.category_group("", "Balo laptop X") == "balo"


# -- H-3: vocabulary of the real catalog ---------------------------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("vali khung nhôm 24 inch", {"category": "vali", "material": "nhom", "size_inch": 24.0}),
    ("phụ kiện vali", {"category": "phukien"}),
    ("thay bánh xe vali", {"category": "phukien", "features": ("banh xe",)}),
    ("vali có bánh xe êm", {"category": "vali", "features": ("banh xe",)}),
    ("vali nhóm mình đi chơi", {"category": "vali"}),  # "nhóm" is not aluminium
    ("balo màu xanh than", {"category": "balo", "colors": ("xanh than",)}),
    ("túi màu ghi", {"category": "tui", "colors": ("xam",)}),
    ("vali 20’’ dưới 1.500.000 VNĐ", {"category": "vali", "size_inch": 20.0, "price_max": 1500000}),
    ("vali 24 icnh", {"category": "vali", "size_inch": 24.0}),
    ("vali 20' màu kem", {"category": "vali", "size_inch": 20.0, "colors": ("kem",)}),
    ("balo size M", {"category": "balo"}),  # letter sizes: no filter (the catalog has none)
    ("vali 2 triệu rưỡi trở xuống", {"category": "vali", "price_max": 2500000}),
    ("balo 800.000đ đổ lại", {"category": "balo", "price_max": 800000}),
])
def test_real_catalog_vocabulary(text, expected):
    assert parse(text).as_dict() == expected
