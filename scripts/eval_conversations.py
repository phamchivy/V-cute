"""Conversation-level eval (P1-8): multi-turn scenarios through the whole bot, rule checks + optional LLM judge.

    python -m scripts.eval_conversations [--judge] [--answer-model qwen/qwen3-14b] [--only s01,s13]
                                         [--phase-f state/conversations-YYYYMMDD-HHMM.md] [--out docs/reports/...]

- Scenarios: tests/eval/conversations.yaml (synthetic, committed). With --phase-f, the customer turns of the real
  Phase F conversations are replayed as well. Their text stays local: the committed report shows only scores; the
  full transcript goes to tests/eval/local/ (gitignored).
- Each customer turn goes through `Orchestrator.handle` (commands, hand-off, pause, state, intent, policy,
  retrieval, structured answer, guard) on the real index (CHROMA_PATH) with the live answer model. Messenger is a
  local capture; no notifier is configured, so the bot must never say "đã báo".
- Rule checks: the turn's expectations plus global rules (see RULES).
- --judge: a stronger OpenRouter model scores every reply 0-2 on: answered the question, appropriate products,
  asked only when needed, natural tone. Token use and cost (OpenRouter list prices) are reported.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import requests
import yaml

from app.channels.messenger.events import ECHO, POSTBACK, TEXT, IncomingEvent
from app.config import get_settings
from app.core import orchestrator as orch_mod
from app.core.policy import closing_question
from app.logging_setup import setup_logging

SCENARIOS = Path("tests/eval/conversations.yaml")
LOCAL_DIR = Path("tests/eval/local")
DEFAULT_JUDGE = "anthropic/claude-sonnet-5.5"
PAGE_ID = "111111111111111"
ADMIN_APP_ID = "263902037430900"
_mids = itertools.count(1)

RULES = {
    "regreet": "chào lại / tự giới thiệu sau lượt đầu",
    "internal_id": "lộ mã nội bộ HP_",
    "false_report": "nói \"đã báo\" khi không có kênh báo nhân viên",
    "plan_products": "số sản phẩm vượt kế hoạch của lượt",
    "stale_colour": "nhắc lại bộ lọc màu cũ",
    "repeat_closing": "lặp lại câu hỏi kết của tin trước",
    "length": "lời văn quá 120 từ",
    "fallback": "câu trả lời dự phòng (lỗi LLM)",
}
_COLOUR = re.compile(r"\b(?:màu|đen|trắng|xám|đỏ|hồng|vàng|tím|xanh|nâu|be|kem|bạc|cam)\b", re.I)
_STALE = re.compile(r"chưa có (?:mẫu |vali |balo )?(?:màu|loại màu)", re.I)
_REGREET = re.compile(r"^\W*(?:dạ\W+)?(?:em\s+)?(?:xin\s+)?chào\b|\bem là v-cute\b", re.I)
_IDENTITY_Q = re.compile(r"\b(?:là ai|bạn là|tên gì|ai tạo|tạo ra|được tạo)\b", re.I)


class CaptureClient:
    """Stands in for the Messenger Send API."""

    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send_text(self, recipient_id: str, text: str, quick_replies=None) -> list[str]:
        self.sent.append((recipient_id, text))
        return [f"m_out_{len(self.sent)}"]

    def typing(self, recipient_id: str, on: bool = True) -> bool:
        return True


@dataclass
class Turn:
    say: str
    reply: Optional[str]
    expect: dict
    latency_s: float = 0.0
    intent: str = ""
    plan_products: str = ""
    plan_max: int = 0
    failures: list[str] = field(default_factory=list)
    judge: Optional[dict] = None

    @property
    def products(self) -> int:
        return len(re.findall(r"^• ", self.reply or "", re.M))


@dataclass
class Conversation:
    id: str
    title: str
    turns: list[Turn]
    local: bool = False  # real customer text: never in the committed report


# -- running -----------------------------------------------------------------------------------------------------
def build(answer_model: str):
    settings = get_settings().model_copy()
    tmp = tempfile.TemporaryDirectory()
    settings.state_db_path = Path(tmp.name) / "eval.db"
    settings.llm_answer_format = settings.llm_answer_format or "json"
    if answer_model:
        settings.openrouter_model = answer_model
    from app.services import build_services

    services = build_services(settings)
    services.warmup()
    services.orchestrator.client = CaptureClient()
    return services, tmp


def run_conversation(services, conv_id: str, title: str, turns: list[dict], hours: str = "on",
                     local: bool = False) -> Conversation:
    orch = services.orchestrator
    orch.in_hours = (lambda: False) if hours == "off" else (lambda: True)
    customer = f"eval_{conv_id}"
    captured: list = []
    original = orch.answer

    def spy(c, q):
        a = original(c, q)
        captured.append(a)
        return a

    orch.answer = spy
    out = Conversation(conv_id, title, [], local)
    try:
        for spec in turns:
            say, expect = spec["say"], spec.get("expect") or {}
            before, n_answers = len(orch.client.sent), len(captured)
            t = time.monotonic()
            orch.handle(_event(customer, say))
            sent = [text for _, text in orch.client.sent[before:]]
            turn = Turn(say, "\n".join(sent) if sent else None, expect, time.monotonic() - t)
            if len(captured) > n_answers:
                a = captured[-1]
                turn.intent = a.intent.intent if a.intent else ""
                if a.plan:
                    turn.plan_products, turn.plan_max = a.plan.products, a.plan.max_products
            out.turns.append(turn)
    finally:
        orch.answer = original
    return out


def _event(customer: str, say: str) -> IncomingEvent:
    mid = f"m_eval_{next(_mids)}"
    if say.startswith("/postback "):
        return IncomingEvent(POSTBACK, customer, PAGE_ID, mid, payload=say.split(" ", 1)[1].strip())
    if say.startswith("/admin "):
        return IncomingEvent(ECHO, customer, PAGE_ID, mid, text=say.split(" ", 1)[1], app_id=ADMIN_APP_ID)
    return IncomingEvent(TEXT, customer, PAGE_ID, mid, text=say)


# -- rule checks -------------------------------------------------------------------------------------------------
def _count_ok(spec, n: int) -> bool:
    if spec is None:
        return True
    s = str(spec).strip()
    if s.isdigit():
        return n == int(s)
    m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", s)
    if m:
        return int(m.group(1)) <= n <= int(m.group(2))
    m = re.fullmatch(r"(<=|>=)\s*(\d+)", s)
    if m:
        return n <= int(m.group(2)) if m.group(1) == "<=" else n >= int(m.group(2))
    raise ValueError(f"bad products expectation {spec!r}")


def prose(reply: str) -> str:
    return "\n".join(l for l in reply.split("\n") if not l.startswith(("• ", "  ", "Link:")))


def check(conv: Conversation) -> None:
    last_reply = ""
    first_reply_seen = False
    for turn in conv.turns:
        e, r = turn.expect, turn.reply
        if e.get("silent"):
            if r:
                turn.failures.append("expected silence")
            continue
        if r is None:
            if e:  # scripted turns expect a reply unless silent
                turn.failures.append("no reply")
            continue
        # expectations
        if "products" in e and not _count_ok(e["products"], turn.products):
            turn.failures.append(f"products {turn.products} (expected {e['products']})")
        for pattern in e.get("must", []):
            if not re.search(pattern, r, re.I):
                turn.failures.append(f"missing /{pattern}/")
        for pattern in e.get("must_not", []):
            if re.search(pattern, r, re.I):
                turn.failures.append(f"must not /{pattern}/")
        # global rules
        if r.strip() == orch_mod.FALLBACK_TEXT:
            turn.failures.append("rule:fallback")
        if (first_reply_seen and not e.get("allow_intro") and _REGREET.search(r)
                and not _IDENTITY_Q.search(turn.say)):
            turn.failures.append("rule:regreet")
        if re.search(r"\bHP_[A-Z0-9]", r):
            turn.failures.append("rule:internal_id")
        if re.search(r"đã báo", r, re.I):
            turn.failures.append("rule:false_report")
        if turn.plan_products:
            limit = 0 if turn.plan_products == "none" else max(turn.plan_max, 1)
            if turn.products > limit:
                turn.failures.append("rule:plan_products")
        if _STALE.search(r) and not _COLOUR.search(turn.say):
            turn.failures.append("rule:stale_colour")
        q = closing_question(r)
        if q and q == closing_question(last_reply):
            turn.failures.append("rule:repeat_closing")
        if len(prose(r).split()) > 120:
            turn.failures.append("rule:length")
        last_reply, first_reply_seen = r, True


# -- judge -------------------------------------------------------------------------------------------------------
JUDGE_PROMPT = """Bạn là giám khảo chấm chất lượng một chatbot tư vấn bán vali, balo, túi trên Messenger (shop "Vali giá tốt", hàng chính hãng Hùng Phát). Bot xưng "em", gọi khách "anh/chị". Dòng bắt đầu bằng "•" là thông tin sản phẩm do hệ thống in từ dữ liệu (đúng), phần còn lại là lời của bot.

Chấm CÂU TRẢ LỜI CUỐI CÙNG của bot, xét cả đoạn hội thoại trước đó. Mỗi tiêu chí cho 0, 1 hoặc 2 điểm:
- answered: trả lời đúng điều khách vừa hỏi/nói (2 = trả lời đúng và đủ; 1 = một phần hoặc vòng vo; 0 = lạc đề/không trả lời).
- products: sản phẩm giới thiệu có hợp nhu cầu khách đã nêu không, số lượng có vừa phải không (2 = hợp; 1 = tạm; 0 = sai/thừa/thiếu rõ). Lượt không cần sản phẩm và bot không đưa sản phẩm: null.
- asking: hỏi lại đúng lúc (2 = chỉ hỏi khi cần, tối đa 1 câu, hoặc không cần hỏi và không hỏi; 1 = câu hỏi thừa/lặp; 0 = cần hỏi mà không hỏi, hoặc hỏi dồn).
- tone: tự nhiên, lịch sự, đúng giọng bạn nữ bán hàng tiếng Việt, không máy móc, không lặp (2/1/0).
- issue: một câu ngắn nêu vấn đề chính (tiếng Việt, không trích nguyên văn tin nhắn của khách), hoặc "" nếu tốt.

Chỉ trả về JSON: {"answered": 0-2, "products": 0-2 hoặc null, "asking": 0-2, "tone": 0-2, "issue": "..."}"""


@dataclass
class JudgeUsage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    failures: int = 0

    def cost(self, prices: tuple[float, float]) -> float:
        return self.prompt_tokens * prices[0] + self.completion_tokens * prices[1]


def model_prices(settings, model: str) -> tuple[float, float]:
    """USD per token (prompt, completion) from OpenRouter's public model list; (0, 0) when unknown."""
    base = settings.provider_env("OPENROUTER", "base_url") or settings.models["llm"]["providers"]["openrouter"]["base_url"]
    try:
        data = requests.get(f"{base.rstrip('/')}/models", timeout=20).json()["data"]
    except (requests.RequestException, ValueError, KeyError):
        return 0.0, 0.0
    for m in data:
        if m.get("id") == model:
            p = m.get("pricing", {})
            return float(p.get("prompt", 0) or 0), float(p.get("completion", 0) or 0)
    return 0.0, 0.0


def judge_all(convs: list[Conversation], model: str) -> JudgeUsage:
    from app.llm.base import LLMError
    from app.llm.factory import build_llm

    settings = get_settings()
    # the answer provider turns reasoning off; strong judges may require it ("Reasoning is mandatory"): keep it low
    llm = build_llm(settings, name="openrouter", overrides={"model": model, "temperature": 0, "max_tokens": 1500,
                                                             "extra_body": {"reasoning": {"effort": "low"}}})
    usage = JudgeUsage()
    for conv in convs:
        history: list[str] = []
        for turn in conv.turns:
            history.append(f"KHÁCH: {turn.say}")
            if not turn.reply:
                continue
            dialogue = "\n".join(history[-12:-1])
            user = (f"Hội thoại trước đó:\n{dialogue or '(không có)'}\n\nTin nhắn mới của khách: {turn.say}\n\n"
                    f"Câu trả lời của bot cần chấm:\n{turn.reply}")
            if turn.expect:
                note = {k: v for k, v in turn.expect.items() if k in ("products",)}
                if note:
                    user += f"\n\n(Kỳ vọng của kịch bản: {json.dumps(note, ensure_ascii=False)})"
            try:
                completion = llm.complete([{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": user}])
            except LLMError:
                usage.failures += 1
                history.append(f"BOT: {turn.reply}")
                continue
            usage.calls += 1
            usage.prompt_tokens += completion.prompt_tokens or 0
            usage.completion_tokens += completion.completion_tokens or 0
            turn.judge = _parse_judge(completion.text)
            if turn.judge is None:
                usage.failures += 1
            history.append(f"BOT: {turn.reply}")
    return usage


def _parse_judge(text: str) -> Optional[dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    out = {}
    for k in ("answered", "products", "asking", "tone"):
        v = data.get(k)
        out[k] = v if v is None or (isinstance(v, (int, float)) and 0 <= v <= 2) else None
    out["issue"] = str(data.get("issue") or "")[:200]
    return out


# -- Phase F transcript ------------------------------------------------------------------------------------------
def phase_f_turns(path: Path) -> list[tuple[str, list[dict]]]:
    """[(conversation id, [{"say": ...}, ...])] from the exported transcript (customer turns only)."""
    convs: list[tuple[str, list[dict]]] = []
    current: Optional[list[dict]] = None
    role, buf = "", []

    def flush():
        if current is not None and role == "Khách" and buf:
            text = "\n".join(b.rstrip() for b in buf).strip()
            if text:
                current.append({"say": text})

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            flush()
            role, buf = "", []
            current = []
            convs.append((f"phase_f_{len(convs) + 1}", current))
            continue
        m = re.match(r"^\*\*(.+?)\*\* ·", line)
        if m:
            flush()
            role, buf = m.group(1), []
            continue
        if role and not line.startswith("_Trạng thái"):
            buf.append(line.rstrip(" "))
    flush()
    return [(cid, turns) for cid, turns in convs if turns]


# -- report ------------------------------------------------------------------------------------------------------
def summary(convs: list[Conversation]) -> dict:
    turns = [t for c in convs for t in c.turns]
    replied = [t for t in turns if t.reply]
    scored = [t for t in turns if t.judge]
    out: dict[str, Any] = {
        "conversations": len(convs),
        "turns": len(turns),
        "turns_pass": sum(not t.failures for t in turns),
        "rule_failures": {},
        "latency_p50": statistics.median([t.latency_s for t in replied]) if replied else 0,
        "latency_p95": _p95([t.latency_s for t in replied]),
    }
    for t in turns:
        for f in t.failures:
            key = f.split(" ")[0] if f.startswith("rule:") else ("expectation")
            out["rule_failures"][key] = out["rule_failures"].get(key, 0) + 1
    if scored:
        for k in ("answered", "products", "asking", "tone"):
            vals = [t.judge[k] for t in scored if t.judge.get(k) is not None]
            out[f"judge_{k}"] = round(sum(vals) / len(vals), 2) if vals else None
        out["judge_low"] = sum(any(t.judge.get(k) == 0 for k in ("answered", "products", "asking", "tone"))
                               for t in scored)
        out["judge_scored"] = len(scored)
    return out


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


def _fmt_judge(j: Optional[dict]) -> str:
    if not j:
        return ""
    return " ".join(f"{k[0].upper()}{'-' if j.get(k) is None else int(j[k])}" for k in ("answered", "products", "asking", "tone"))


def report(convs: list[Conversation], args, usage: Optional[JudgeUsage], prices, answer_model: str,
           with_local_text: bool) -> str:
    scripted = [c for c in convs if not c.local]
    local = [c for c in convs if c.local]
    lines = [f"# Conversation eval ({time.strftime('%Y-%m-%d')})", "",
             f"Answer model: `{answer_model}` · answer format: json · judge: "
             f"{'`' + args.judge_model + '`' if usage else 'off'}", ""]
    for name, group in (("Scripted scenarios", scripted), ("Phase F replay (customer turns only)", local)):
        if not group:
            continue
        s = summary(group)
        lines += [f"## {name}", "",
                  f"- {s['conversations']} conversations, {s['turns']} turns; rule checks pass: "
                  f"**{s['turns_pass']}/{s['turns']} ({100 * s['turns_pass'] / max(s['turns'], 1):.0f}%)**",
                  f"- latency per reply: p50 {s['latency_p50']:.1f}s, p95 {s['latency_p95']:.1f}s"]
        if s["rule_failures"]:
            lines.append("- failures: " + ", ".join(f"{k} {v}" for k, v in sorted(s["rule_failures"].items())))
        if "judge_scored" in s:
            lines.append(f"- judge (0-2, {s['judge_scored']} replies): answered {s['judge_answered']}, products "
                         f"{s['judge_products']}, asking {s['judge_asking']}, tone {s['judge_tone']}; replies with a 0: "
                         f"{s['judge_low']}")
        lines.append("")
    if usage:
        cost = usage.cost(prices)
        lines += ["## Judge cost", "",
                  f"- {usage.calls} calls, {usage.prompt_tokens} prompt + {usage.completion_tokens} completion tokens, "
                  f"failures {usage.failures}; list price ${prices[0] * 1e6:.2f} / ${prices[1] * 1e6:.2f} per M tokens "
                  f"→ **${cost:.3f}**", ""]
    lines += ["## Turns", "", "Judge: A answered, P products, Q asking, T tone (0-2, - = n/a).", ""]
    for c in convs:
        lines.append(f"### {c.id} — {c.title}")
        lines.append("")
        for i, t in enumerate(c.turns, 1):
            status = "PASS" if not t.failures else "FAIL: " + "; ".join(t.failures)
            meta = f"intent {t.intent or '-'}, plan {t.plan_products or '-'}/{t.plan_max}, {t.products} sp, {t.latency_s:.1f}s"
            judge = _fmt_judge(t.judge)
            if c.local and not with_local_text:
                issue = ""
                lines.append(f"- turn {i}: {status} · {meta}" + (f" · judge {judge}" if judge else "") + issue)
                continue
            lines.append(f"**{i}. Khách:** {t.say}")
            lines.append("")
            lines.append("**Bot:** " + ("_(im lặng)_" if t.reply is None else t.reply.replace("\n", "  \n")))
            lines.append("")
            lines.append(f"_{status} · {meta}" + (f" · judge {judge}" if judge else "")
                         + (f" — {t.judge['issue']}" if t.judge and t.judge.get("issue") else "") + "_")
            lines.append("")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", default=str(SCENARIOS))
    p.add_argument("--only", default="", help="comma-separated scenario ids")
    p.add_argument("--phase-f", default="", help="exported Phase F transcript (local file, never committed)")
    p.add_argument("--judge", action="store_true")
    p.add_argument("--judge-model", default=DEFAULT_JUDGE)
    p.add_argument("--answer-model", default="", help="OpenRouter model for the answers (default: config)")
    p.add_argument("--out", default="", help="committed report (Phase F turns without text)")
    p.add_argument("--local-out", default="", help="full transcript incl. Phase F text (default tests/eval/local/...)")
    args = p.parse_args(argv)

    setup_logging("WARNING")
    settings = get_settings()
    answer_model = args.answer_model or settings.openrouter_model or settings.models["llm"]["providers"]["openrouter"]["model"]
    services, tmp = build(args.answer_model)
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    convs: list[Conversation] = []
    try:
        for spec in yaml.safe_load(Path(args.file).read_text(encoding="utf-8")):
            if only and spec["id"] not in only:
                continue
            convs.append(run_conversation(services, spec["id"], spec.get("title", ""), spec["turns"],
                                          spec.get("hours", "on")))
            print(f"{spec['id']}: done", file=sys.stderr)
        if args.phase_f:
            for cid, turns in phase_f_turns(Path(args.phase_f)):
                convs.append(run_conversation(services, cid, "Phase F", turns, local=True))
                print(f"{cid}: done", file=sys.stderr)
    finally:
        services.shutdown()
        tmp.cleanup()
    for c in convs:
        check(c)
    usage, prices = None, (0.0, 0.0)
    if args.judge:
        usage = judge_all(convs, args.judge_model)
        prices = model_prices(settings, args.judge_model)
    slug = answer_model.replace("/", "_")
    out = Path(args.out or f"docs/reports/P1-8-conversations-{slug}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(convs, args, usage, prices, answer_model, with_local_text=False), encoding="utf-8")
    local = Path(args.local_out or LOCAL_DIR / f"P1-8-conversations-{slug}-full.md")
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(report(convs, args, usage, prices, answer_model, with_local_text=True), encoding="utf-8")
    s = summary(convs)
    print(json.dumps({k: v for k, v in s.items()}, ensure_ascii=False))
    print(f"report: {out}\nfull transcript (local): {local}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
