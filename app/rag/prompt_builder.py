"""Chat messages for the LLM: system prompt + last turns + question with retrieved products."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from app.llm.base import Message
from app.rag.query_parser import FILTER_LABELS, SORT_FIRST, SORT_LABELS
from app.rag.retriever import RetrievedProduct, SearchResult

SECTION = "[PRODUCT_RECOMMENDATION]"
NO_PRODUCTS = "(Không tìm thấy sản phẩm nào khớp trong kho dữ liệu của shop.)"
ROLE_MAP = {"user": "user", "assistant": "assistant", "staff": "assistant"}
STAFF_PREFIX = "[Tin nhắn do nhân viên shop gửi, không phải V-Cute]"


def _load_section(text: str, section: str) -> str:
    start = text.find(section)
    if start == -1:
        raise ValueError(f"template section {section} not found")
    start += len(section)
    end = text.find("\n[", start)
    return text[start : end if end != -1 else len(text)].strip()


UNPRICED_NOTE = (
    "GIÁ: các sản phẩm dưới đây CHƯA CÓ GIÁ niêm yết (Giá: liên hệ). Không đoán giá, không nói mẫu nào rẻ hơn "
    "hay đắt hơn, không nói shop có hay không có mẫu trong mức giá đó; mời khách nhắn \"gặp nhân viên\" để được báo giá."
)


def search_note(result: SearchResult) -> str:
    """What the catalog search established, so the model can (or must not) say "all", "none", "cheapest"."""
    note = _filter_note(result)
    if getattr(result, "unpriced", False):
        note = f"{note}\n{UNPRICED_NOTE}" if note else UNPRICED_NOTE
    return note


def _filter_note(result: SearchResult) -> str:
    c = result.constraints
    if not result.filtered or c is None or not c.filters():
        return ""
    wanted = c.describe()
    if result.relaxed:
        dropped = ", ".join(FILTER_LABELS[name] for name in result.relaxed)
        return (
            f"KẾT QUẢ TRA CỨU TOÀN BỘ KHO: shop KHÔNG có sản phẩm nào đúng yêu cầu ({wanted}). "
            f"Các sản phẩm dưới đây là gần nhất (không đúng về: {dropped}). Hãy nói rõ với khách là shop không có "
            "mẫu đúng yêu cầu, rồi giới thiệu mẫu gần nhất và nói rõ nó khác yêu cầu ở điểm nào."
        )
    if result.complete:
        note = (
            f"KẾT QUẢ TRA CỨU TOÀN BỘ KHO: các sản phẩm dưới đây là TẤT CẢ sản phẩm đúng yêu cầu ({wanted}); "
            "ngoài các mẫu này shop không còn mẫu nào khác đúng yêu cầu đó."
        )
    else:
        note = (
            f"KẾT QUẢ TRA CỨU: có {result.matched} sản phẩm đúng yêu cầu ({wanted}); dưới đây là "
            f"{len(result.products)} dòng phù hợp nhất, KHÔNG phải tất cả."
        )
    if c.sort:
        note += (
            f" Danh sách đã xếp theo {SORT_LABELS[c.sort]}: sản phẩm đầu tiên là {SORT_FIRST[c.sort]} "
            "trong các sản phẩm đúng yêu cầu."
        )
    return note


class PromptBuilder:
    def __init__(self, prompts_dir: str | Path):
        prompts_dir = Path(prompts_dir)
        self.system_prompt = (prompts_dir / "system_prompt.txt").read_text(encoding="utf-8").strip()
        templates = (prompts_dir / "query_templates.txt").read_text(encoding="utf-8")
        self.template = _load_section(templates, SECTION)

    @staticmethod
    def format_products(products: Sequence[RetrievedProduct], note: str = "") -> str:
        body = (
            "\n\n".join(f"Sản phẩm {i} (mã {p.id}):\n{p.document}" for i, p in enumerate(products, 1))
            if products else NO_PRODUCTS
        )
        return f"{note}\n\n{body}" if note else body

    def build(
        self,
        question: str,
        products: Sequence[RetrievedProduct],
        history: Sequence[tuple[str, str]] = (),
        note: str = "",
        address: str = "anh/chị",
    ) -> list[Message]:
        messages: list[Message] = [{"role": "system", "content": self.system_prompt}]
        for role, text in history:
            if role in ROLE_MAP and text:
                # staff replies are labelled so the model does not take over the staff persona
                content = f"{STAFF_PREFIX} {text}" if role == "staff" else text
                messages.append({"role": ROLE_MAP[role], "content": content})
        user = self.template.format(
            system_prompt="",  # older templates had this placeholder; the system prompt now has its own message
            retrieved_products=self.format_products(products, note),
            user_question=question,
            address=address,
        ).strip()
        messages.append({"role": "user", "content": user})
        return messages
