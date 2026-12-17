from app.rag.prompt_builder import NO_PRODUCTS, STAFF_PREFIX, PromptBuilder
from app.rag.retriever import RetrievedProduct


def test_build_messages_with_history_and_products():
    pb = PromptBuilder("config/prompts")
    products = [RetrievedProduct(id="HP-2103-20", name="Vali A", score=0.9, document="Tên sản phẩm: Vali A\nGiá: 1.190.000đ")]
    history = [("user", "vali 20 inch"), ("assistant", "Dạ có Vali A"), ("staff", "Em là nhân viên ạ")]
    msgs = pb.build("cái đó giá bao nhiêu?", products, history)
    assert msgs[0]["role"] == "system" and "V-Cute" in msgs[0]["content"]
    assert "Xưng hô: em – anh/chị." in msgs[-1]["content"]
    assert [m["role"] for m in msgs[1:4]] == ["user", "assistant", "assistant"]
    assert msgs[1]["content"] == "vali 20 inch"
    assert msgs[3]["content"] == f"{STAFF_PREFIX} Em là nhân viên ạ"  # staff labelled, not impersonated
    last = msgs[-1]
    assert last["role"] == "user"
    assert "cái đó giá bao nhiêu?" in last["content"]
    assert "Sản phẩm 1 (mã HP-2103-20)" in last["content"] and "1.190.000đ" in last["content"]
    assert "{" not in last["content"]  # all placeholders filled


def test_no_products_message():
    msgs = PromptBuilder("config/prompts").build("áo khoác", [], [])
    assert NO_PRODUCTS in msgs[-1]["content"]
    assert len(msgs) == 2
