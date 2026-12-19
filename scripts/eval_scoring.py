"""Machine checks for the eval answers (tests/eval/questions.yaml), used by `python -m scripts.eval_questions --score`.

Content checks (on the last answer of an item):
  must_mention      every entry must appear
  must_not_mention  no entry may appear
  must_not_claim    no entry may appear (a wrong claim such as "không có vali dưới")
  first_product     every entry must appear in the first product the answer shows (its first "•" line, else its
                    first sentence that names a size): the first suggestion must fit the need (P0.6-3)
An entry is text with "|" between alternatives, compared on `normalise()`d text (no diacritics, case or punctuation).
An alternative that is a price ("590.000đ") matches the same amount written any way ("590k", "590 nghìn").
"re:<regex>" is one regex (no alternative splitting) searched in the normalised text.

Persona checks (on every answer): words, emoji, banned words, product lines, links; English words and promises
come from the answer guard; "anh"/"chị" alone while the customer has not said who they are (P0.6-1).
"Ends with a question" is reported but does not fail an item.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from app.data.attributes import fold
from app.rag.persona import DEFAULT_ADDRESS, count_emoji, fix_address, strip_emoji
from app.rag.query_parser import price_amounts

CHECK_KEYS = ("must_mention", "must_not_mention", "must_not_claim", "first_product")
MAX_WORDS, MAX_EMOJI, MAX_PRODUCTS, MAX_LINKS = 130, 2, 3, 1  # P0.6-4: 130 words
BANNED = ("khách iu", "khách yêu", "bạn iu", "bố mẹ", "hihi", "hehe", "zị", "dzị", "nì", "hem", "thui", "lun",
          "đóa", "khum", "hok", "nhoa", "v-cute nè", "khác yêu cầu", "kết quả tra cứu")
_BANNED_RE = [(w, re.compile(rf"(?<!\w){re.escape(w)}(?!\w)")) for w in BANNED]
_BULLET = re.compile(r"^\s*(?:[•*-]|\d+[.)])\s", re.M)
_LINK = re.compile(r"https?://\S+")


def normalise(text: str) -> str:
    """'Vali UZO-6101, 2.6kg!' -> 'vali uzo 6101 2 6 kg'."""
    t = fold(text)
    t = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", t)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _is_price(alt: str) -> list[int]:
    """Amounts of an alternative written only as a price ("590.000đ", "1,2 triệu"), else []."""
    if not re.fullmatch(r"[\d.,\s]+(?:đ|d|k|nghìn|ngàn|triệu|tr|vnđ|vnd)", alt.strip(), re.I):
        return []
    return price_amounts(alt)


def mentions(text: str, entry: str) -> bool:
    norm = normalise(text)
    entry = str(entry)
    if entry.startswith("re:"):
        return re.search(entry[3:], norm) is not None
    padded = f" {norm} "
    amounts: set[int] | None = None
    for alt in (a.strip() for a in entry.split("|")):
        if not alt:
            continue
        price = _is_price(alt)
        if price:
            if amounts is None:
                amounts = set(price_amounts(text))
            if amounts & set(price):
                return True
        elif f" {normalise(alt)} " in padded:
            return True
    return False


def first_product(text: str) -> str:
    """The first product the answer shows: its first bullet line, else the first sentence naming a size."""
    for line in (text or "").split("\n"):
        if _BULLET.match(line):
            return line
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text or ""):
        if re.search(r"\d{2}\s*(?:inch|\")", sentence):
            return sentence
    return ""


def check_content(item: dict, text: str) -> list[str]:
    fails = [f"missing: {e}" for e in item.get("must_mention", []) if not mentions(text, e)]
    first = first_product(text)
    fails += [f"first product without: {e}" for e in item.get("first_product", []) if not mentions(first, e)]
    fails += [f"must not mention: {e}" for e in item.get("must_not_mention", []) if mentions(text, e)]
    fails += [f"wrong claim: {e}" for e in item.get("must_not_claim", []) if mentions(text, e)]
    return fails


@dataclass
class Persona:
    words: int
    emoji: int
    products: int
    links: int
    banned: list[str] = field(default_factory=list)
    english: list[str] = field(default_factory=list)
    ends_with_question: bool = True
    promises: list[str] = field(default_factory=list)  # kinds from app.rag.answer_guard.PROMISES
    guessed_address: bool = False  # "anh"/"chị" alone for a customer who has not said who they are

    def failures(self) -> list[str]:
        out = []
        if self.words > MAX_WORDS:
            out.append(f"{self.words} words > {MAX_WORDS}")
        if self.emoji > MAX_EMOJI:
            out.append(f"{self.emoji} emoji > {MAX_EMOJI}")
        if self.products > MAX_PRODUCTS:
            out.append(f"{self.products} product lines > {MAX_PRODUCTS}")
        if self.links > MAX_LINKS:
            out.append(f"{self.links} links > {MAX_LINKS}")
        if self.banned:
            out.append("banned: " + ", ".join(self.banned))
        if self.english:
            out.append("English: " + ", ".join(self.english))
        if self.promises:
            out.append("promise: " + ", ".join(self.promises))
        if self.guessed_address:
            out.append('"anh"/"chị" guessed')
        return out


def persona(text: str, english: Iterable[str] = (), promises: Iterable[str] = (), address: str = "") -> Persona:
    """`address`: the form the bot should use ("anh/chị" when the customer has not identified themselves)."""
    text = text or ""
    lower = text.lower()
    return Persona(
        words=len(text.split()),
        emoji=count_emoji(text),
        products=len(_BULLET.findall(text)),
        links=len(_LINK.findall(text)),
        banned=[w for w, rx in _BANNED_RE if rx.search(lower)],
        english=list(english),
        ends_with_question=strip_emoji(text).rstrip().endswith("?"),
        promises=list(promises),
        guessed_address=address == DEFAULT_ADDRESS and fix_address(text, DEFAULT_ADDRESS) != text,
    )


@dataclass
class ItemScore:
    id: str
    content: list[str] = field(default_factory=list)
    persona: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # the LLM failed and the fallback text was sent

    @property
    def passed(self) -> bool:
        return not self.content and not self.persona and not self.errors

    def reasons(self) -> list[str]:
        return self.errors + self.content + self.persona


def score_item(item: dict, texts: Sequence[str], personas: Sequence[Persona],
               llm_errors: Sequence[bool] = ()) -> ItemScore:
    """`texts` / `personas` / `llm_errors`: one per turn, in order; content checks use the last answer.

    A turn answered with the fallback text (LLM error) fails the item as an error; content is not checked then.
    """
    score = ItemScore(item["id"])

    def prefix(n: int) -> str:
        return f"turn {n}: " if len(texts) > 1 else ""

    score.errors = [prefix(n) + "LLM error, fallback sent" for n, failed in enumerate(llm_errors, 1) if failed]
    if not score.errors:
        score.content = check_content(item, texts[-1] if texts else "")
    for n, p in enumerate(personas, 1):
        score.persona += [prefix(n) + f for f in p.failures()]
    return score


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (q in 0..100); 0.0 for no values."""
    v = sorted(values)
    if not v:
        return 0.0
    k = (len(v) - 1) * q / 100
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def validate(items: Sequence[dict]) -> list[str]:
    """Problems in the question file (empty when it is well-formed)."""
    problems, seen = [], set()
    for item in items:
        iid = item.get("id", "?")
        if iid in seen:
            problems.append(f"{iid}: duplicate id")
        seen.add(iid)
        if not (item.get("question") or item.get("turns")):
            problems.append(f"{iid}: no question/turns")
        if not any(item.get(k) for k in CHECK_KEYS):
            problems.append(f"{iid}: no machine check ({', '.join(CHECK_KEYS)})")
        for key in CHECK_KEYS:
            for entry in item.get(key, []) or []:
                if str(entry).startswith("re:"):
                    try:
                        re.compile(str(entry)[3:])
                    except re.error as exc:
                        problems.append(f"{iid}: bad regex {entry!r}: {exc}")
    return problems
