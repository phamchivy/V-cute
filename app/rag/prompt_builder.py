"""Chat messages for the LLM: system prompt + last turns + question with retrieved products."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from app.llm.base import Message
from app.rag.retriever import RetrievedProduct

SECTION = "[PRODUCT_RECOMMENDATION]"
NO_PRODUCTS = "(Không tìm thấy sản phẩm nào khớp trong kho dữ liệu của shop.)"
ROLE_MAP = {"user": "user", "assistant": "assistant", "staff": "assistant"}
STAFF_PREFIX = "[Tin nhắn do nhân viên shop gửi, không phải V-CUTE]"


def _load_section(text: str, section: str) -> str:
    start = text.find(section)
    if start == -1:
        raise ValueError(f"template section {section} not found")
    start += len(section)
    end = text.find("\n[", start)
    return text[start : end if end != -1 else len(text)].strip()


class PromptBuilder:
    def __init__(self, prompts_dir: str | Path):
        prompts_dir = Path(prompts_dir)
        self.system_prompt = (prompts_dir / "system_prompt.txt").read_text(encoding="utf-8").strip()
        templates = (prompts_dir / "query_templates.txt").read_text(encoding="utf-8")
        self.template = _load_section(templates, SECTION)

    @staticmethod
    def format_products(products: Sequence[RetrievedProduct]) -> str:
        if not products:
            return NO_PRODUCTS
        return "\n\n".join(f"Sản phẩm {i} (mã {p.id}):\n{p.document}" for i, p in enumerate(products, 1))

    def build(self, question: str, products: Sequence[RetrievedProduct], history: Sequence[tuple[str, str]] = ()) -> list[Message]:
        messages: list[Message] = [{"role": "system", "content": self.system_prompt}]
        for role, text in history:
            if role in ROLE_MAP and text:
                # staff replies are labelled so the model does not take over the staff persona
                content = f"{STAFF_PREFIX} {text}" if role == "staff" else text
                messages.append({"role": ROLE_MAP[role], "content": content})
        user = self.template.format(
            system_prompt="",  # older templates had this placeholder; the system prompt now has its own message
            retrieved_products=self.format_products(products),
            user_question=question,
        ).strip()
        messages.append({"role": "user", "content": user})
        return messages
