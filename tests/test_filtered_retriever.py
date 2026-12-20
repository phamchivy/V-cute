import pytest

from app.rag.chroma_retriever import open_client
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.prompt_builder import search_note
from app.rag.query_parser import parse, parse_conversation


@pytest.fixture
def retriever(chroma_index, fake_embedder):
    path, name = chroma_index
    r = FilteredRetriever(path, name, fake_embedder)
    r.warmup()
    return r


def ask(retriever, text, k=6, previous=()):
    return retriever.retrieve(text, k, parse_conversation(text, previous))


def ids(result):
    return set(result.product_ids)


def test_ready_and_unfiltered_search(retriever):
    assert retriever.is_ready() and retriever.status() == {"index": True, "model": True}
    products = retriever.search("balo laptop 15.6 inch", 3)
    assert products[0].id == "MC-M602"


def test_price_filter_q04(retriever):
    result = ask(retriever, "Có vali nào dưới 800 nghìn không?")
    assert ids(result) == {"PIKA-PP-18", "UZO-6101-20"}
    assert result.complete and not result.relaxed and result.matched == 2
    note = search_note(result)
    assert "TẤT CẢ" in note and "vali, giá dưới 800.000đ" in note


def test_colour_filter_q29(retriever):
    result = ask(retriever, "Vali màu hồng cho con gái")
    assert ids(result) == {"HP-2103-20", "HP-2103-24", "UZO-6101-20", "UZO-6101-24"}  # 2103-28 has no pink
    assert result.complete


def test_feature_filter_q06_only_tsa(retriever):
    result = ask(retriever, "Mình cần vali có khóa TSA để đi Mỹ")
    assert ids(result) == {"HP-2103-20", "HP-2103-24", "HP-2103-28", "HP-805-20", "HP-805-28",
                           "TK-301-20", "TK-301-24", "TK-301-28"}
    assert all("Khóa TSA" in p.document for p in result.products)


def test_size_variants_are_grouped(retriever):
    result = ask(retriever, "vali vải TravelKing 301")
    tk = next(p for p in result.products if p.id == "TK-301")
    assert tk.variant_ids == ("TK-301-20", "TK-301-24", "TK-301-28")
    doc = tk.document
    assert doc.startswith("Tên sản phẩm: Vali vải TravelKing 301 (có 3 size)")
    assert "- 20 inch: Vali cabin; Giá: 890.000đ" in doc and "TK-301-20" not in doc  # no internal ids (P1-0)
    assert "- 28 inch: Vali ký gửi; Giá: 1.290.000đ" in doc and "Trọng lượng: 4.2 kg" in doc
    assert "Tính năng riêng: Ngăn trước đựng laptop 14 inch" in doc  # only the 20 inch has it


def test_single_matching_size_uses_the_flat_document(retriever):
    result = ask(retriever, "Cho mình link vali UZO 20 inch")
    uzo = next(p for p in result.products if p.product_ids == ("UZO-6101-20",))
    assert uzo.id == "UZO-6101-20" and "Link: https://hungphat.example/san-pham/vali-uzo-6101-20" in uzo.document


def test_sort_cheapest_follow_up_q27(retriever):
    result = ask(retriever, "mẫu rẻ nhất trong đó là mẫu nào?", previous=["Tư vấn vali 24 inch"])
    assert result.products[0].product_ids == ("UZO-6101-24",)
    assert "rẻ nhất" in search_note(result)


def test_lightest_q30(retriever):
    result = ask(retriever, "valy 24in nao nhe nhat")
    assert result.products[0].product_ids == ("SU-505-24",)


def test_larger_size_follow_up_lists_every_size_q28(retriever):
    result = ask(retriever, "còn size lớn hơn của mẫu đó không?", previous=["vali vải 20 inch"])
    tk = next(p for p in result.products if p.id == "TK-301")
    assert len(tk.variant_ids) == 3


def test_nothing_matches_relaxes_price_and_says_so(retriever):
    result = ask(retriever, "vali dưới 500k")
    assert result.relaxed == ("price",) and not result.complete and result.matched == 0
    assert result.products[0].product_ids == ("PIKA-PP-18",)  # closest price above 500k
    note = search_note(result)
    assert "KHÔNG có sản phẩm nào đúng yêu cầu (vali, giá dưới 500.000đ)" in note and "giá" in note


def test_relax_colour_first(retriever):
    result = ask(retriever, "vali 18 inch màu hồng")
    assert result.relaxed == ("colors",) and ids(result) == {"PIKA-PP-18"}


def test_incomplete_list_is_flagged(retriever):
    result = retriever.retrieve("vali", 2, parse("vali"))
    assert len(result.products) == 2 and not result.complete and result.matched == 12
    assert "KHÔNG phải tất cả" in search_note(result)


def test_no_filters_no_note(retriever):
    result = ask(retriever, "Xin chào")
    assert result.filtered and search_note(result) == "" and len(result.products) == 6


def test_old_index_is_refused(tmp_path, fake_embedder):
    client = open_client(tmp_path / "old")
    col = client.create_collection("old", metadata={"hnsw:space": "cosine"}, embedding_function=None)
    col.add(ids=["A"], documents=["a"], metadatas=[{"id": "A", "name": "a"}], embeddings=fake_embedder.encode(["a"]))
    r = FilteredRetriever(tmp_path / "old", "old", fake_embedder)
    with pytest.raises(ValueError, match="re-run"):
        r.warmup()
    assert not r.is_ready() and r.status()["index"] is False
