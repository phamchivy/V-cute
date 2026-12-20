"""Chat messages for the LLM: system prompt + last turns + question with retrieved products."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

from app.llm.base import Message
from app.rag.query_parser import FILTER_LABELS, SORT_FIRST, SORT_LABELS
from app.rag.retriever import RetrievedProduct, SearchResult

SECTION = "[PRODUCT_RECOMMENDATION]"
JSON_SECTION = "[PRODUCT_RECOMMENDATION_JSON]"  # structured answers (P1-5)
NO_PRODUCTS = "(Không tìm thấy sản phẩm nào khớp trong kho dữ liệu của shop.)"
NO_PRODUCTS_TURN = "(Lượt này không giới thiệu sản phẩm.)"
DEFAULT_INSTRUCTIONS = ("- Giới thiệu tối đa 3 sản phẩm phù hợp nhất, trả lời đúng câu khách hỏi; chỉ hỏi lại khi cần.")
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
    notes = [_filter_note(result), trip_note(result.constraints)]
    if getattr(result, "unpriced", False):
        notes.append(UNPRICED_NOTE)
    return "\n".join(n for n in notes if n)


def trip_note(c) -> str:
    """The size that fits the trip the customer described (soft hint: the list is ranked by it, not filtered)."""
    if c is None or not getattr(c, "trip_sizes", ()) or c.size_inch is not None or c.category not in (None, "vali"):
        return ""
    sizes = " hoặc ".join(f"{int(s)} inch" for s in c.trip_sizes)
    return (f"NHU CẦU: khách đi {c.trip} → size vali hợp nhất là {sizes}. Sản phẩm đầu tiên giới thiệu phải có size đó "
            "(nêu đúng size đó, kèm giá và trọng lượng của size đó); size khác chỉ nhắc sau, nếu cần.")


def _filter_note(result: SearchResult) -> str:
    c = result.constraints
    if not result.filtered or c is None or not c.filters():
        return ""
    wanted = c.describe()
    no_colour_data = any("Màu sắc" not in p.document for p in result.products)
    if result.relaxed and set(result.relaxed) == {"colors"} and no_colour_data:
        return (
            f"KẾT QUẢ TRA CỨU: dữ liệu chưa ghi mẫu nào có màu khách hỏi ({wanted}); nhiều mẫu chưa có thông tin màu. "
            "KHÔNG nói shop không có màu đó: nói em chưa có thông tin mẫu nào có màu đó, mời khách xem ảnh ở link "
            "hoặc nhắn \"gặp nhân viên\" để hỏi màu; có thể gợi ý mẫu gần nhất dưới đây."
        )
    if result.relaxed:
        dropped = ", ".join(FILTER_LABELS[name] for name in result.relaxed)
        return (
            f"KẾT QUẢ TRA CỨU TOÀN BỘ KHO: shop KHÔNG có sản phẩm nào đúng yêu cầu ({wanted}). "
            f"Các sản phẩm dưới đây là mẫu gần nhất, khác ở: {dropped}. Nói tự nhiên như người bán hàng, ví dụ: "
            "\"Dạ shop chưa có vali 32 inch ạ, size lớn nhất bên em là 28 inch nè\", rồi giới thiệu mẫu gần nhất. "
            "Không viết các cụm \"khác yêu cầu\", \"không đúng về\", \"yêu cầu của anh/chị\"."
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


SHOP_INFO_HEADER = (
    "THÔNG TIN CỬA HÀNG (nguồn duy nhất về shop: địa chỉ, hotline, giờ trực, giao hàng, phí ship, thanh toán, bảo hành, "
    "đổi trả, khuyến mãi; chỉ nói những gì ghi ở đây, việc gì ở đây ghi là có thì em được nói là có; mục ghi "
    "\"(chưa có)\" nghĩa là EM CHƯA CÓ THÔNG TIN (không phải shop không có): nói \"em chưa có thông tin về ... ạ\" và mời "
    "khách nhắn \"gặp nhân viên\", không nói shop có hay không có):"
)


def load_shop_info(path: str | Path | None) -> str:
    """Text of config/shop_info.md without Markdown emphasis, or "" when there is none (then the bot says it has no
    such information). The emphasis is dropped so the model does not copy "**" into its answers."""
    if not path:
        return ""
    path = Path(path)
    if not path.is_file():
        return ""
    return plain_text(path.read_text(encoding="utf-8"))


def plain_text(markdown: str) -> str:
    text = markdown.replace("**", "")
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"\1", text)  # *italic*
    return text.strip()


class PromptBuilder:
    def __init__(self, prompts_dir: str | Path, shop_info: str = ""):
        prompts_dir = Path(prompts_dir)
        self.system_prompt = (prompts_dir / "system_prompt.txt").read_text(encoding="utf-8").strip()
        self.shop_info = shop_info.strip()
        if self.shop_info:
            self.system_prompt += f"\n\n{SHOP_INFO_HEADER}\n{self.shop_info}"
        templates = (prompts_dir / "query_templates.txt").read_text(encoding="utf-8")
        self.template = _load_section(templates, SECTION)
        self.json_template = _load_section(templates, JSON_SECTION) if JSON_SECTION in templates else ""

    @staticmethod
    def format_products(products: Sequence[RetrievedProduct], note: str = "", facts: str = "",
                        no_products: str = NO_PRODUCTS, labels: bool = False) -> str:
        """`labels`: candidate codes [P1], [P2] ... for structured answers instead of "Sản phẩm 1:"."""
        head = (lambda i: f"[P{i}]") if labels else (lambda i: f"Sản phẩm {i}:")
        body = (
            "\n\n".join(f"{head(i)}\n{p.document}" for i, p in enumerate(products, 1))
            if products else no_products
        )
        if facts and products:
            body = f"{body}\n\n{facts}"
        return f"{note}\n\n{body}" if note else body

    def build(
        self,
        question: str,
        products: Sequence[RetrievedProduct],
        history: Sequence[tuple[str, str]] = (),
        note: str = "",
        address: str = "anh/chị",
        facts: str = "",
        instructions: str = "",
        with_products: bool = True,
        extra_system: str = "",
        structured: bool = False,
    ) -> list[Message]:
        """`structured`: ask for the JSON answer of P1-5 (app/rag/structured.py), when the templates have it."""
        structured = structured and bool(self.json_template)
        system = f"{self.system_prompt}\n\n{extra_system}" if extra_system else self.system_prompt
        messages: list[Message] = [{"role": "system", "content": system}]
        for role, text in history:
            if role in ROLE_MAP and text:
                # staff replies are labelled so the model does not take over the staff persona
                content = f"{STAFF_PREFIX} {text}" if role == "staff" else text
                messages.append({"role": ROLE_MAP[role], "content": content})
        template = self.json_template if structured else self.template
        user = template.format(
            system_prompt="",  # older templates had this placeholder; the system prompt now has its own message
            retrieved_products=self.format_products(products, note, facts,
                                                    NO_PRODUCTS if with_products else NO_PRODUCTS_TURN, structured),
            user_question=question,
            address=address,
            turn_instructions=instructions or DEFAULT_INSTRUCTIONS,
        ).strip()
        messages.append({"role": "user", "content": user})
        return messages
