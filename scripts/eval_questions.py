"""Run tests/eval/questions.yaml through the real retriever + LLM (no Messenger) and print the answers.

    python -m scripts.eval_questions [--file tests/eval/questions.yaml] [--only q01,q26] [--out answers.md]
    python -m scripts.eval_questions --score [--out docs/reports/P0.5-eval.md] [--min-pass 0.9]

--score adds the machine checks of scripts/eval_scoring.py: PASS/FAIL per question, persona checks on every answer,
latency p50/p95. It writes the report to --out (default docs/reports/P0.5-eval.md) and exits 1 below --min-pass.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Optional

import yaml

from app.config import get_settings
from app.logging_setup import setup_logging
from app.rag.answer_guard import AnswerGuard
from app.services import build_services
from scripts import eval_scoring as sc

DEFAULT_SCORE_OUT = "docs/reports/P0.5-eval.md"


@dataclass
class Turn:
    question: str
    answer: Any  # app.core.orchestrator.Answer
    seconds: float
    persona: Optional[sc.Persona] = None


@dataclass
class Result:
    item: dict
    turns: list[Turn] = field(default_factory=list)
    score: Optional[sc.ItemScore] = None


def _turn_block(turn: Turn) -> list[str]:
    a = turn.answer
    out = [f"**Khách:** {turn.question}\n"]
    search = a.search
    if search and search.filtered and search.constraints and search.constraints.filters():
        relaxed = f" (không khớp, nới: {', '.join(search.relaxed)})" if search.relaxed else ""
        complete = ", đủ hết" if search.complete else ""
        out.append(f"_Bộ lọc: {search.constraints.describe()}{relaxed}{complete}_\n")
    flags = ("" if a.ok else ", FALLBACK") + ("" if a.guard == "ok" else f", guard: {a.guard}")
    out.append(f"**Bot** ({turn.seconds:.1f}s{flags}; sản phẩm: {', '.join(a.product_ids)}):\n")
    out.append(a.text + "\n")
    return out


def _result_block(r: Result) -> list[str]:
    block = [f"## {r.item['id']}", f"_Expect: {r.item.get('expect', '')}_\n"]
    for turn in r.turns:
        block += _turn_block(turn)
    if r.score:
        why = "" if r.score.passed else " — " + "; ".join(r.score.reasons())
        block.append(f"**Score: {'PASS' if r.score.passed else 'FAIL'}**{why}\n")
    return block


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _stat_row(name: str, values: list[float], fmt: str = "{:.1f}") -> str:
    if not values:
        return f"| {name} | – | – | – |"
    return "| " + " | ".join([name] + [fmt.format(v) for v in
                                       (sc.percentile(values, 50), sc.percentile(values, 95), max(values))]) + " |"


def score_report(title: str, results: list[Result], warmup: float) -> list[str]:
    scores = [r.score for r in results]
    turns = [t for r in results for t in r.turns]
    personas = [t.persona for t in turns]
    n, passed = len(scores), sum(s.passed for s in scores)
    words = [p.words for p in personas]

    def over(attr: str, limit: int) -> str:
        values = [getattr(p, attr) for p in personas]
        return f"max {max(values)}, over the limit: {sum(v > limit for v in values)}"

    guards = Counter(t.answer.guard for t in turns)
    lines = [
        f"# {title}", "",
        f"{date.today()} · {n} questions · {len(turns)} answers · warm-up {warmup:.1f}s", "",
        f"**PASS {passed}/{n} ({passed / n:.0%})** · content fails: {sum(bool(s.content) for s in scores)}"
        f" · persona fails: {sum(bool(s.persona) for s in scores)}", "",
        "## Persona (every answer)", "",
        "| Check | Limit | Result |", "| --- | --- | --- |",
        f"| Words | ≤ {sc.MAX_WORDS} | median {statistics.median(words):.0f}, {over('words', sc.MAX_WORDS)} |",
        f"| Emoji | ≤ {sc.MAX_EMOJI} | {over('emoji', sc.MAX_EMOJI)} |",
        f"| Product lines | ≤ {sc.MAX_PRODUCTS} | {over('products', sc.MAX_PRODUCTS)} |",
        f"| Links | ≤ {sc.MAX_LINKS} | {over('links', sc.MAX_LINKS)} |",
        f"| Banned words | 0 | answers with one: {sum(bool(p.banned) for p in personas)} |",
        f"| English words | 0 | answers with one: {sum(bool(p.english) for p in personas)} |",
        f"| Ends with a question | info only | {sum(p.ends_with_question for p in personas)}/{len(personas)} |",
        "",
        f"Answer guard: ok {guards['ok']}, regenerated {guards['regenerated']}, template {guards['template']}.", "",
        "## Latency (seconds per answer)", "",
        "| Stage | p50 | p95 | max |", "| --- | ---: | ---: | ---: |",
        _stat_row("total", [t.seconds for t in turns]),
        "",
        "## Per question", "",
        "| Id | Result | Why | Words | Seconds |", "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        s = r.score
        lines.append(f"| {s.id} | {'PASS' if s.passed else '**FAIL**'} | {_cell('; '.join(s.reasons()))} "
                     f"| {', '.join(str(t.persona.words) for t in r.turns)} "
                     f"| {', '.join(f'{t.seconds:.1f}' for t in r.turns)} |")
    lines += ["", "## Transcript", ""]
    for r in results:
        lines += _result_block(r)
    return lines


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", default="tests/eval/questions.yaml")
    p.add_argument("--only", default="", help="comma-separated ids")
    p.add_argument("--out", help=f"also write the transcript (Markdown) to this file (--score: {DEFAULT_SCORE_OUT})")
    p.add_argument("--score", action="store_true", help="machine checks + PASS/FAIL report")
    p.add_argument("--min-pass", type=float, default=0.9, help="--score: exit 1 below this PASS rate")
    args = p.parse_args(argv)

    items = yaml.safe_load(Path(args.file).read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]
    if args.score:
        problems = sc.validate(items)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 2

    settings = get_settings().model_copy()
    setup_logging("WARNING")
    guard = AnswerGuard()
    results: list[Result] = []
    with tempfile.TemporaryDirectory() as tmp:
        settings.state_db_path = Path(tmp) / "eval.db"  # never touch the real conversation state
        services = build_services(settings)
        t0 = time.monotonic()
        services.warmup()
        warmup = time.monotonic() - t0
        if not services.retriever.is_ready():
            print("retriever not ready (run `python -m pipelines.ingest` first)", file=sys.stderr)
            return 2
        title = f"Eval answers ({services.llm.name}: {services.llm.model}, top_k={services.orchestrator.top_k})"
        orch, store = services.orchestrator, services.store
        for item in items:
            result, asked = Result(item), []
            customer = f"eval-{item['id']}"
            for q in item.get("turns") or [item["question"]]:
                t = time.monotonic()
                answer = orch.answer(customer, q)
                turn = Turn(q, answer, time.monotonic() - t)
                store.add_message(customer, "user", q)
                store.add_message(customer, "assistant", answer.text)
                asked.append(q)
                if args.score:
                    products = answer.search.products if answer.search else []
                    turn.persona = sc.persona(answer.text, guard.check(answer.text, products, asked).english)
                result.turns.append(turn)
            if args.score:
                result.score = sc.score_item(item, [t.answer.text for t in result.turns],
                                             [t.persona for t in result.turns])
            results.append(result)
            print("\n".join(_result_block(result)), flush=True)
        services.shutdown()

    if args.score:
        lines = score_report(title, results, warmup)
        out = args.out or DEFAULT_SCORE_OUT
    else:
        lines = [f"# {title}", f"_warm-up {warmup:.1f}s_", ""]
        for r in results:
            lines += _result_block(r)
        out = args.out
    if out:
        Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.score:
        passed = sum(r.score.passed for r in results)
        print(f"PASS {passed}/{len(results)}" + (f" -> {out}" if out else ""))
        return 0 if results and passed / len(results) >= args.min_pass else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
