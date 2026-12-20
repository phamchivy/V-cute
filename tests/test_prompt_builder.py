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
    assert "Sản phẩm 1:\nTên sản phẩm: Vali A" in last["content"] and "1.190.000đ" in last["content"]
    assert "HP-2103-20" not in last["content"]  # no internal ids in the prompt (P1-0)
    assert "{" not in last["content"]  # all placeholders filled


def test_no_products_message():
    msgs = PromptBuilder("config/prompts").build("áo khoác", [], [])
    assert NO_PRODUCTS in msgs[-1]["content"]
    assert len(msgs) == 2


# -- P0.6-5 shop information (optional file) ------------------------------------------------------------------
def test_without_shop_info_nothing_changes(tmp_path):
    from app.rag.prompt_builder import SHOP_INFO_HEADER, load_shop_info

    assert load_shop_info(tmp_path / "missing.md") == "" and load_shop_info(None) == ""
    pb = PromptBuilder("config/prompts")
    assert SHOP_INFO_HEADER not in pb.system_prompt
    assert "Không có thông tin thì nói thật là em chưa có thông tin đó và mời khách nhắn \"gặp nhân viên\"" in pb.system_prompt


def test_shop_info_is_added_and_allows_its_numbers(tmp_path):
    from app.rag.answer_guard import AnswerGuard
    from app.rag.prompt_builder import SHOP_INFO_HEADER, load_shop_info
    from tests.test_answer_guard import UZO

    path = tmp_path / "shop_info.md"
    path.write_text("- Hotline: 1900 0000\n- Miễn phí vận chuyển cho đơn từ 500.000đ\n- Đổi trả trong 7 ngày\n", encoding="utf-8")
    info = load_shop_info(path)
    pb = PromptBuilder("config/prompts", info)
    assert pb.system_prompt.endswith(f"{SHOP_INFO_HEADER}\n{info}")
    answer = "Dạ bên em miễn phí vận chuyển cho đơn từ 500.000đ ạ, vali UZO 6101 size 20 inch giá 790.000đ nha."
    assert AnswerGuard(shop_info=info).check(answer, [UZO]).ok
    report = AnswerGuard().check(answer, [UZO])
    assert report.kinds == ["price", "promise"]  # without the file: invented threshold and promise


def test_services_load_shop_info(settings, chroma_index, fake_embedder, tmp_path):
    from app.rag.filtered_retriever import FilteredRetriever
    from app.services import build_services
    from tests.test_orchestrator import FakeLLM

    path = tmp_path / "shop_info.md"
    path.write_text("- Bảo hành 2 năm\n", encoding="utf-8")
    s = settings.model_copy(update={"shop_info_path": path})
    services = build_services(s, retriever=FilteredRetriever(*chroma_index, fake_embedder), llm=FakeLLM())
    assert "Bảo hành 2 năm" in services.orchestrator.prompts.system_prompt
    assert services.orchestrator.guard.shop_info == "- Bảo hành 2 năm"
    services.shutdown()
