"""V-Cute persona helpers: how to address the customer, and a deterministic tidy-up of the model's wording.

The persona itself lives in config/prompts/system_prompt.txt. `tidy()` only removes what the prompt forbids and
models still produce now and then (teencode, "hihi", "~", too many emoji); it never changes facts.
"""
from __future__ import annotations

import re
from typing import Iterable

DEFAULT_ADDRESS = "anh/chị"
MAX_EMOJI = 2

# the customer addresses the shop as "bạn" ("bạn ơi", "shop bạn", "bạn tư vấn giúp mình") -> answer with "bạn".
# "bạn gái", "bạn mình", "cho bạn" are about a friend, not about us.
_CUSTOMER_SAYS_BAN = re.compile(
    r"(?<!cho )(?<!của )(?<!với )(?<!và )(?<!tặng )\bbạn\b"
    r"(?!\s+(?:gái|trai|bè|mình|tôi|tui|tớ|em|anh|chị|thân|học|của|ấy|đó|nữ|nam)\b)",
    re.IGNORECASE,
)

_INTERJECTIONS = re.compile(r"[\s,]*\b(?:hihi+|hehe+|hì hì|hí hí|haha+|kaka+)\b[\s!.~]*", re.IGNORECASE)
_TEENCODE = {
    "zị": "vậy", "dzị": "vậy", "dzậy": "vậy", "nì": "này", "hem": "không", "hông": "không", "thui": "thôi",
    "lun": "luôn", "đóa": "đó", "iu": "yêu", "hok": "không", "khum": "không", "nhoa": "nha", "dza": "vậy",
}
_TEENCODE_RE = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, _TEENCODE)) + r")(?!\w)", re.IGNORECASE)
_PET_NAMES = re.compile(r"\b(?:khách iu|khách yêu|bạn iu|bạn yêu)\b", re.IGNORECASE)
_NAME_NE = re.compile(r"\b(V-?CUTE)\s+nè\b", re.IGNORECASE)  # "em là V-Cute nè" -> "em là V-Cute"
# emoji: pictographs, symbols, arrows, flags; with skin tones, variation selector 16 and ZWJ sequences
_PICTO = "".join(f"{chr(a)}-{chr(b)}" for a, b in ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0x2190, 0x21FF)))
_PICTO += "".join(map(chr, (0x2B50, 0x2B55, 0x2934, 0x2935, 0x3030, 0x303D)))
_VS16, _ZWJ = chr(0xFE0F), chr(0x200D)
_EMOJI = re.compile(
    f"(?:[{chr(0x1F1E6)}-{chr(0x1F1FF)}]{{2}}|[{_PICTO}])"
    f"[{_VS16}{chr(0x1F3FB)}-{chr(0x1F3FF)}]*(?:{_ZWJ}[{_PICTO}]{_VS16}?)*"
)


def address_form(customer_texts: Iterable[str]) -> str:
    """'bạn' if the customer called us 'bạn' in this conversation, else 'anh/chị'."""
    return "bạn" if any(_CUSTOMER_SAYS_BAN.search(t or "") for t in customer_texts) else DEFAULT_ADDRESS


def count_emoji(text: str) -> int:
    return len(_EMOJI.findall(text or ""))


def strip_emoji(text: str) -> str:
    return _EMOJI.sub("", text or "")


def tidy(text: str, address: str = DEFAULT_ADDRESS, max_emoji: int = MAX_EMOJI) -> str:
    def keep_case(word: str, repl: str) -> str:
        return repl[:1].upper() + repl[1:] if word[:1].isupper() else repl

    text = _INTERJECTIONS.sub(" ", text)
    text = _TEENCODE_RE.sub(lambda m: keep_case(m.group(1), _TEENCODE[m.group(1).lower()]), text)
    text = _PET_NAMES.sub(lambda m: keep_case(m.group(0), address), text)
    text = _NAME_NE.sub("V-Cute", text)
    text = text.replace("~", "")
    seen = 0

    def cap(m: re.Match) -> str:
        nonlocal seen
        seen += 1
        return m.group(0) if seen <= max_emoji else ""

    text = _EMOJI.sub(cap, text)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r" +([,.!?])", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
