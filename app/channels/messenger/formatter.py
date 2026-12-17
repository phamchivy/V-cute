"""Make LLM output readable in Messenger (plain text, no Markdown rendering).

Moved from facebook_bot/core/response_formatter.py. Kept: clean-up and bullets. Removed: random tone
swaps ("không"->"hơm", "anh"->"cậu", ...) and random interjections, which changed facts and were not
reproducible; the cute tone is set by config/prompts/system_prompt.txt. Length is handled by the client
(splits > 2000 chars instead of truncating).
"""
from __future__ import annotations

import re

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_BOLD = re.compile(r"(\*\*|__)(.+?)\1", re.DOTALL)
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_BULLET = re.compile(r"^(\s*)[-*+]\s+", re.MULTILINE)
_HR = re.compile(r"^\s*([-*_]\s*){3,}$", re.MULTILINE)


class ResponseFormatter:
    def __init__(self, fallback: str = "Dạ em chưa trả lời được câu này, anh/chị hỏi lại giúp em nha."):
        self.fallback = fallback

    def format(self, text: str) -> str:
        text = _THINK.sub("", text or "")
        text = text.replace("\r\n", "\n").replace("```", "").replace("`", "")
        text = _HR.sub("", text)
        text = _LINK.sub(r"\1: \2", text)
        text = _HEADING.sub("", text)
        text = _BULLET.sub(r"\1• ", text)
        text = _BOLD.sub(r"\2", text)
        text = _ITALIC.sub(r"\1", text)
        text = "\n".join(line.rstrip() for line in text.split("\n"))
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return text or self.fallback
