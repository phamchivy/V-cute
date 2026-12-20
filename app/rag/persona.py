"""V-Cute persona helpers: how to address the customer, and a deterministic tidy-up of the model's wording.

Form of address (P0.6-1): "anh/chị" by default; "anh" or "chị" alone only after the customer identified
themselves in this conversation ("anh cần...", "chị muốn...", "mình là nữ"), stored per sender; "bạn" when the
customer calls us "bạn". Without an identification, `fix_address()` turns a standalone "anh"/"chị" the model
used for the customer back into "anh/chị".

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
# internal product ids ("HP_8D7081BC", "mã HP_TVK8090_V1"): never for customers (P1-0)
_INTERNAL_ID = re.compile(r"\s*\(?\b(?:mã\s+)?HP_[A-Z0-9][A-Z0-9_-]*\b\)?", re.IGNORECASE)
# prompt wording the model sometimes copies to the customer (P0.6-4, q40: "Dạ khác yêu cầu của anh/chị ở chỗ ...")
_LEAK_DIFF = re.compile(
    r"(?:\bdạ,?\s+)?(?:(?:mẫu|các mẫu|sản phẩm) (?:này|đó|trên) )?khác (?:với )?(?:yêu cầu|nhu cầu)(?: của [\w/]+)?"
    r"(?: ở (?:chỗ|điểm)| là)(?: là)?:?\s*",
    re.IGNORECASE,
)
_LEAK_LOOKUP = re.compile(r"\b(?:theo |dựa trên )?(?:phần )?kết quả tra cứu(?: toàn bộ kho)?(?: thì)?,?\s*(\w)", re.IGNORECASE)
# emoji: pictographs, symbols, arrows, flags; with skin tones, variation selector 16 and ZWJ sequences
_PICTO = "".join(f"{chr(a)}-{chr(b)}" for a, b in ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0x2190, 0x21FF)))
_PICTO += "".join(map(chr, (0x2B50, 0x2B55, 0x2934, 0x2935, 0x3030, 0x303D)))
_VS16, _ZWJ = chr(0xFE0F), chr(0x200D)
_EMOJI = re.compile(
    f"(?:[{chr(0x1F1E6)}-{chr(0x1F1FF)}]{{2}}|[{_PICTO}])"
    f"[{_VS16}{chr(0x1F3FB)}-{chr(0x1F3FF)}]*(?:{_ZWJ}[{_PICTO}]{_VS16}?)*"
)


IDENTIFIED = ("anh", "chị")
# words after "anh"/"chị" that make it someone else or not a pronoun at all: "anh trai", "chị gái", "anh ấy",
# "anh chị em", "anh xã", "chị Lan" (a name: capitalised word, checked separately)
_KIN = r"(?:trai|gái|ấy|họ|em|chị|anh|xã|rể|dâu|cả|hai|ba|tư|út|kia|đó|này|ta|của)"
_KIN_CUSTOMER = r"(?:trai|gái|gai|ấy|ay|họ|em|chị|chi|anh|xã|rể|dâu|cả|hai|ba|tư|út|kia|của|cua)"
_SELF_VERB = (
    r"(?:cần|can|muốn|muon|đang|dang|tìm|tim|hỏi|hoi|mua|định|dinh|thích|thich|xem|lấy|lay|sắp|sap|"
    r"chuẩn bị|chuan bi|tính|tinh|đi|di|ở|o|có|co|hay|thấy|thay|mới|moi|vừa|vua|order|đặt|dat|ưng|ung|chọn|chon)"
)
# "anh cần vali", "Chị muốn hỏi", "dạ anh đang tìm" ("chị" needs its diacritics: folded "chi" is "chỉ"/"gì")
_SELF_SUBJECT = re.compile(
    rf"(?:^|[.,!?;:\n]|\b(?:dạ|da|vâng|vang|ừ|uh|ok|à|a|mà|ma|thì|thi|nên|nen|giờ|gio|nay|hôm nay)\s)\s*(anh|chị)\s+{_SELF_VERB}\b",
    re.IGNORECASE,
)
# "tư vấn cho anh", "giúp chị với", "báo giá anh" (not "cho anh trai", "giúp chị gái")
_SELF_OBJECT = re.compile(
    rf"\b(?:cho|giúp|giup|tư vấn|tu van|với|voi|báo|bao|gửi|gui|chỉ|bảo)\s+(anh|chị)\b(?!\s+{_KIN_CUSTOMER}\b)(?!/)",
    re.IGNORECASE,
)
_SELF_GENDER = re.compile(
    r"\b(?:mình|minh|tôi|toi|tớ|to|tui|em|tao)\s+là\s+(nam|nữ|con trai|con gái|đàn ông|đàn bà|phụ nữ|con gai|con trai)\b",
    re.IGNORECASE,
)
_GENDER_ADDRESS = {"nam": "anh", "con trai": "anh", "đàn ông": "anh", "nữ": "chị", "con gái": "chị", "con gai": "chị",
                   "đàn bà": "chị", "phụ nữ": "chị"}


def self_identification(text: str) -> str:
    """'anh' / 'chị' when the customer calls themselves so in `text` (last one wins), else ''."""
    text = text or ""
    found: list[tuple[int, str]] = []
    for m in _SELF_GENDER.finditer(text):
        found.append((m.start(), _GENDER_ADDRESS[m.group(1).lower()]))
    for pattern in (_SELF_SUBJECT, _SELF_OBJECT):
        for m in pattern.finditer(text):
            word = m.group(1)
            if word.lower() == "chị" or word.lower() == "anh":
                found.append((m.start(1), word.lower()))
    return max(found)[1] if found else ""


def identify_in(customer_texts: Iterable[str]) -> str:
    """The latest self-identification over the customer's messages (oldest first)."""
    out = ""
    for text in customer_texts:
        out = self_identification(text) or out
    return out


def address_form(customer_texts: Iterable[str], identified: str = "") -> str:
    """'anh'/'chị' once the customer said who they are (stored for the sender: P1-8, the eval judge flagged a bot
    that answered a self-declared "chị" with "bạn"); else 'bạn' if the customer called us 'bạn'; else 'anh'/'chị'
    found in these texts; else 'anh/chị'."""
    texts = list(customer_texts)
    if identified in IDENTIFIED:
        return identified
    if any(_CUSTOMER_SAYS_BAN.search(t or "") for t in texts):
        return "bạn"
    who = identify_in(texts) or identified
    return who if who in IDENTIFIED else DEFAULT_ADDRESS


# a standalone "anh"/"chị": not "anh/chị", "anh chị", "chị/anh", not "anh trai", "chị gái", "anh ấy" ...
_STANDALONE = re.compile(
    rf"(?<![\w/])([Aa]nh|ANH|[Cc]hị|CHỊ)(?![\w/])(?!\s+(?i:{_KIN})(?![\w]))(?!\s+[A-ZĐ][a-zà-ỹđ]+)"
)
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|«[^»\n]*»|'[^'\n]*'")


def fix_address(text: str, address: str, protected: Iterable[str] = ()) -> str:
    """Without an identification ('anh/chị'), a standalone 'anh'/'chị' for the customer becomes 'anh/chị'.

    Product names (`protected`) and quoted phrases are left alone. 'anh chị' and 'anh/chị' are already fine.
    """
    if address != DEFAULT_ADDRESS or not text:
        return text
    keep: list[tuple[int, int]] = [m.span() for m in _QUOTED.finditer(text)]
    low = text.lower()
    for name in protected:
        name = (name or "").strip().lower()
        if len(name) < 3:
            continue
        start = low.find(name)
        while start != -1:
            keep.append((start, start + len(name)))
            start = low.find(name, start + 1)

    def repl(m: re.Match) -> str:
        if any(s <= m.start() < e for s, e in keep):
            return m.group(0)
        # "anh chị" written as two words: leave it
        before = text[max(0, m.start() - 4) : m.start()].lower()
        if m.group(1).lower() == "chị" and before.endswith("anh "):
            return m.group(0)
        return ("A" if m.group(1)[0].isupper() else "a") + "nh/chị"

    return _STANDALONE.sub(repl, text)


def count_emoji(text: str) -> int:
    return len(_EMOJI.findall(text or ""))


def strip_emoji(text: str) -> str:
    return _EMOJI.sub("", text or "")


def _sentence_case(text: str, start: int, repl: str) -> str:
    before = text[:start].rstrip(" ")
    at_start = not before or before[-1] in ".!?\n"
    return repl[:1].upper() + repl[1:] if at_start and repl else repl


MAX_WORDS = 130  # hard limit (P0.6-4); the prompt asks for 60-100, at most 120


def word_count(text: str) -> int:
    return len((text or "").split())


def trim_words(text: str, limit: int = MAX_WORDS) -> str:
    """Shorten a too-long answer without inventing anything: keep the first line and the closing question, drop the
    lines (then sentences) just before the question until it fits."""
    if word_count(text) <= limit:
        return text
    lines = [line for line in text.split("\n") if line.strip()]
    question = lines.pop() if len(lines) > 1 and lines[-1].rstrip().endswith("?") else ""
    while len(lines) > 1 and word_count("\n".join(lines + [question])) > limit:
        lines.pop()
    body = "\n".join(lines)
    while word_count(body + " " + question) > limit:
        sentences = re.split(r"(?<=[.!?])\s+", body)
        if len(sentences) > 1:
            body = " ".join(sentences[:-1])
        else:
            words = body.split()
            body = " ".join(words[: max(limit - word_count(question), 1)]).rstrip(",;:") + "..."
            break
    return "\n".join(x for x in (body, question) if x)


MAX_LINKS = 1
_INCH_MARK = re.compile(r"\b(\d{2}(?:[.,]\d)?)\s*(?:\"|”|''|′′)(?=[\s,.;:)/–-]|$)")  # 20" -> 20 inch
_URL = re.compile(r"https?://[^\s)]*[^\s).,;!?]")
_LINK_LEAD = re.compile(r"\s*[,;:(–-]?\s*(?:\blink\b|\bxem (?:tại|thêm)\b)[^\n]{0,80}?$", re.IGNORECASE)


def cap_links(text: str, max_links: int = MAX_LINKS) -> str:
    """Keep the first `max_links` URLs; drop the others with their "link: ..." lead-in (same line)."""
    urls = list(_URL.finditer(text))
    for m in reversed(urls[max_links:]):
        start = m.start()
        lead = _LINK_LEAD.search(text[:start].rsplit("\n", 1)[-1])
        if lead:
            start -= len(text[:start].rsplit("\n", 1)[-1]) - lead.start()
        text = re.sub(r"\s*(?:,|\bvà|\bhoặc)\s*$", "", text[:start]) + text[m.end():]
    return text


def tidy(text: str, address: str = DEFAULT_ADDRESS, max_emoji: int = MAX_EMOJI) -> str:
    def keep_case(word: str, repl: str) -> str:
        return repl[:1].upper() + repl[1:] if word[:1].isupper() else repl

    text = _INTERJECTIONS.sub(" ", text)
    text = _TEENCODE_RE.sub(lambda m: keep_case(m.group(1), _TEENCODE[m.group(1).lower()]), text)
    text = _PET_NAMES.sub(lambda m: keep_case(m.group(0), address), text)
    text = _NAME_NE.sub("V-Cute", text)
    text = _INTERNAL_ID.sub("", text)
    text = _LEAK_DIFF.sub(lambda m: _sentence_case(text, m.start(), "điểm khác là "), text)
    text = _LEAK_LOOKUP.sub(lambda m: _sentence_case(text, m.start(), m.group(1)) or m.group(1), text)
    text = text.replace("~", "")
    text = _INCH_MARK.sub(r"\1 inch", text)
    text = cap_links(text)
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
