"""P1-7: price / colour / stock sheet merged into the catalog at ingest."""
from pathlib import Path

import pytest

from app.data.schema import Product
from app.rag.answer_guard import AnswerGuard
from app.rag.filtered_retriever import group_document
from app.rag.retriever import RetrievedProduct
from app.rag import structured as sa
from pipelines import price_sheet as ps

TEMPLATE = Path(__file__).parent.parent / "data" / "input" / "price_sheet_template.csv"


def catalog():
    def p(pid, size, family="HP_HP-620", name="Vali nhựa Hùng Phát 620"):
        return Product(id=pid, name=f"{name} ({size})", category="Vali nhựa", size=size, family=family, weight="3kg")
    return [p("HP_HP-620_V1", "20 inch"), p("HP_HP-620_V2", "24 inch"),
            p("HP_HP-6200_V1", "20 inch", "HP_HP-6200", "Vali nhựa Hùng Phát 6200"),
            p("HP_TK-301_V1", "20 inch", "HP_TK-301", "Vali vải TravelKing 301"),
            p("HP_UZO-301_V1", "20 inch", "HP_UZO-301", "Vali nhựa Uzo 301")]


def sheet(tmp_path, text, name="s.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return ps.read_sheet(path)


@pytest.mark.parametrize("text,value", [("1.290.000", 1290000), ("1290000", 1290000), ("1,29tr", 1290000),
                                        ("790k", 790000), ("1.290.000đ", 1290000), ("", None), ("liên hệ", None)])
def test_parse_price(text, value):
    assert ps.parse_price(text) == value


def test_parse_stock_and_colors():
    assert ps.parse_stock("Còn") is True and ps.parse_stock("hết") is False and ps.parse_stock("") is None
    with pytest.raises(ValueError):
        ps.parse_stock("có lẽ")
    assert ps.parse_colors("Đen, Xám/Xanh navy| Be") == ["Đen", "Xám", "Xanh navy", "Be"]


def test_merge_by_name_size_sku_and_report(tmp_path):
    rows = sheet(tmp_path, "sku,name,size,price,colors,in_stock,note\n"
                           ",Vali nhựa Hùng Phát 620,24 inch,1.290.000,\"Đen, Xám\",còn,\n"
                           "HP_HP-620_V1,,,990000,,hết,về hàng cuối tháng\n"
                           ",Hùng Phát 6200,,1.100.000,,,\n"           # by model number, every size
                           ",Vali 301,,500000,,,\n"                     # 301: TravelKing and Uzo -> ambiguous
                           ",Vali nhựa Hùng Phát 999,,1.000.000,,,\n"   # unknown
                           ",Vali nhựa Hùng Phát 620,28 inch,1.500.000,,,\n"  # size the line does not have
                           ",Vali nhựa Hùng Phát 620,20 inch,abc,,maybe,\n"
                           ",,,,,,\n")
    products, report = ps.merge(catalog(), rows)
    by = {p.id: p for p in products}
    assert (by["HP_HP-620_V2"].price, by["HP_HP-620_V2"].colors, by["HP_HP-620_V2"].in_stock) == (1290000, ["Đen", "Xám"], True)
    assert (by["HP_HP-620_V1"].price, by["HP_HP-620_V1"].in_stock, by["HP_HP-620_V1"].note) == (990000, False, "về hàng cuối tháng")
    assert by["HP_HP-6200_V1"].price == 1100000
    assert by["HP_TK-301_V1"].price is None and by["HP_UZO-301_V1"].price is None
    assert report.ambiguous == ["dòng 5: Vali 301"]
    assert report.unmatched == ["dòng 6: Vali nhựa Hùng Phát 999", "dòng 7: Vali nhựa Hùng Phát 620 28 inch"]
    assert report.invalid == ["dòng 8: Vali nhựa Hùng Phát 620 20 inch: giá 'abc', in_stock 'maybe'"]
    assert catalog()[0].price is None  # the input is not changed
    text = "\n".join(report.lines())
    assert "3 sản phẩm được cập nhật" in text and "Không khớp sản phẩm nào (2)" in text


def test_semicolon_csv(tmp_path):
    rows = sheet(tmp_path, "sku;name;size;price;colors;in_stock;note\nHP_HP-620_V2;;;1.290.000;Đen;;\n")
    assert rows[0].sku == "HP_HP-620_V2" and rows[0].price == 1290000 and rows[0].colors == ["Đen"]


def test_template_reads():
    rows = ps.read_sheet(TEMPLATE)
    assert [r.problems for r in rows] == [[], [], []]
    assert rows[0].price == 1290000 and rows[1].in_stock is False


def test_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.append(list(ps.COLUMNS))
    wb.active.append(["HP_HP-620_V2", "", "", 1290000, "Đen", "còn", ""])
    wb.save(tmp_path / "s.xlsx")
    assert ps.read_sheet(tmp_path / "s.xlsx")[0].price == 1290000


def test_merged_values_reach_the_documents_guard_and_rendering(tmp_path):
    rows = sheet(tmp_path, "sku,name,size,price,colors,in_stock,note\n"
                           "HP_HP-620_V2,,,1.290.000,\"Đen, Xám\",còn,\nHP_HP-620_V1,,,990000,,hết,về hàng cuối tháng\n")
    products, _ = ps.merge(catalog()[:2], rows)
    single = products[1].to_document()
    assert "Giá: 1.290.000đ" in single and "Màu sắc: Đen, Xám" in single and "Tình trạng: còn hàng" in single
    assert Product.from_metadata(products[1].to_metadata()).in_stock is True

    from app.rag.filtered_retriever import CatalogItem
    doc = group_document([CatalogItem.from_metadata(p.to_metadata()) for p in products])
    assert "Tình trạng: tạm hết hàng; Ghi chú: về hàng cuối tháng" in doc
    entry = RetrievedProduct("HP_HP-620", "Vali nhựa Hùng Phát 620", 0.9, doc, {})
    line, _ = sa.product_line(entry, fallback_sizes=[24])
    assert "1.290.000đ" in line and "còn hàng" in line
    # the guard lets the answer state stock the sheet gives, and still blocks it without data
    guard = AnswerGuard()
    assert guard.check("Dạ mẫu 620 size 24 inch còn hàng ạ, giá 1.290.000đ.", [entry]).ok
    bare = RetrievedProduct("X", "Vali X", 0.5, "Tên sản phẩm: Vali X\nGiá: liên hệ", {})
    assert "promise" in guard.check("Dạ mẫu này còn hàng ạ.", [bare]).kinds

