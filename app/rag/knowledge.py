"""Curated general knowledge (P1-4): config/knowledge/*.md, loaded by topic, no vector search.

Phase F: "khung nhôm có gì tốt", "khung nhôm vs vải chọn cái nào", "1 tuần nên size nào", "5 màu hot trend" got
generic or invented answers. The shop owner reviews these short files (each starts with a "> Trạng thái" line);
the bot uses them as general advice, never as facts about one product.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from app.data.attributes import fold

HEADER = ("KIẾN THỨC CHUNG (đã soạn sẵn để tư vấn; nói như lời khuyên chung, không phải thông số của một mẫu; "
          "thông số mẫu nào chỉ lấy từ danh sách sản phẩm):")
TOPIC_PATTERNS = {
    "materials": r"\b(?:chat lieu|nhua|vai|abs|pc|pp|nhom|khung|polycarbonate|loai nao (?:tot|ben)|nen chon loai)\b",
    "sizes": r"\b(?:size|inch|co nao|may ngay|tuan|thang|xach tay|ky gui|cabin|may bay|bao nhieu kg|du hoc)\b",
    "anti_break": r"\b(?:vo|be|va dap|chac chan|chac|ben|mop|nut|soc)\b",
    "tsa": r"\btsa\b|\bkhoa\b",
    # "hãng" (brand) folds to "hang" like "hàng" (goods): only with a question word after it
    "brands": r"\bhang (?:nao|gi|khac|uy tin|tot)\b|\b(?:thuong hieu|uy tin|travel ?king|uzo|pika|marcello)\b",
    "colors": r"\b(?:hot trend|xu huong|thinh hanh|mau (?:nao|gi) (?:dep|hot|dang)|mau hot|nen chon mau)\b",
    "care": r"\b(?:bao quan|ve sinh|giat|lau|thay (?:banh|khoa|tay keo)|sua|hong)\b",
}


class Knowledge:
    def __init__(self, sections: dict[str, str]):
        self.sections = sections

    @classmethod
    def load(cls, directory: str | Path | None) -> "Knowledge":
        sections: dict[str, str] = {}
        if directory and Path(directory).is_dir():
            for path in sorted(Path(directory).glob("*.md")):
                lines = [line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith(">")]
                sections[path.stem] = "\n".join(lines).strip()
        return cls(sections)

    def topics_for(self, text: str) -> list[str]:
        t = fold(text)
        return [name for name, pattern in TOPIC_PATTERNS.items() if name in self.sections and re.search(pattern, t)]

    def block(self, topics: Iterable[str]) -> str:
        chosen = [self.sections[t] for t in dict.fromkeys(topics) if t in self.sections]
        return f"{HEADER}\n" + "\n\n".join(chosen) if chosen else ""

    def text(self, topics: Iterable[str]) -> str:
        return "\n".join(self.sections[t] for t in dict.fromkeys(topics) if t in self.sections)
