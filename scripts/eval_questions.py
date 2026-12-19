"""Run tests/eval/questions.yaml through the real retriever + LLM (no Messenger) and print the answers.

    python -m scripts.eval_questions [--file tests/eval/questions.yaml] [--only q01,q26] [--out answers.md]
    python -m scripts.eval_questions --score [--catalog fixture|real] [--out ...] [--min-pass 0.9]

--catalog picks the question file and the index: fixture = tests/eval/questions.yaml on CHROMA_PATH_FIXTURE
(default data/chroma_fixture, built from tests/fixtures/sample_products.json); real = tests/eval/questions_real.yaml
on CHROMA_PATH (the real catalog). Without --catalog: --file on CHROMA_PATH, as before.

--score adds the machine checks of scripts/eval_scoring.py: PASS/FAIL per question, persona checks on every answer,
latency p50/p95 per stage, tokens. Items whose answer was the fallback (LLM error) are asked once more at the end
(--no-retry to skip). It writes the report to --out (default docs/reports/P0.5-eval.md) and exits 1 below --min-pass.
"""
from __future__ import annotations

import argparse
import os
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
from app.rag.persona import address_form
from app.services import build_services
from scripts import eval_scoring as sc

DEFAULT_SCORE_OUT = "docs/reports/P0.6-eval-{catalog}.md"
CATALOGS = {
    "fixture": ("tests/eval/questions.yaml", "CHROMA_PATH_FIXTURE", "data/chroma_fixture"),
    "real": ("tests/eval/questions_real.yaml", "CHROMA_PATH", "data/chroma"),
}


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
    discarded: list[Turn] = field(default_factory=list)  # first attempt, when it hit an LLM error and was re-asked

    def rescore(self) -> None:
        self.score = sc.score_item(self.item, [t.answer.text for t in self.turns], [t.persona for t in self.turns],
                                   [not t.answer.ok for t in self.turns])


def _turn_block(turn: Turn) -> list[str]:
    a = turn.answer
    out = [f"**Khách:** {turn.question}\n"]
    search = a.search
    if search and search.filtered and search.constraints and search.constraints.filters():
        relaxed = f" (không khớp, nới: {', '.join(search.relaxed)})" if search.relaxed else ""
        complete = ", đủ hết" if search.complete else ""
        out.append(f"_Bộ lọc: {search.constraints.describe()}{relaxed}{complete}_\n")
    flags = ("" if a.ok else ", FALLBACK") + ("" if a.guard == "ok" else f", guard: {a.guard}")
    stats = getattr(a, "stats", None)
    if stats and stats.llm_calls:
        tokens = f", {stats.prompt_tokens}+{stats.completion_tokens} tokens" if stats.prompt_tokens is not None else ""
        flags += f"; llm {stats.llm_ms / 1000:.1f}s{tokens}"
    out.append(f"**Bot** ({turn.seconds:.1f}s{flags}; sản phẩm: {', '.join(a.product_ids)}):\n")
    out.append(a.text + "\n")
    return out


def _result_block(r: Result) -> list[str]:
    block = [f"## {r.item['id']}", f"_Expect: {r.item.get('expect', '')}_\n"]
    if r.discarded:
        block.append("_Re-asked: the first attempt hit an LLM error (fallback sent); this is the second attempt._\n")
    for turn in r.turns:
        block += _turn_block(turn)
    if r.score:
        why = "" if r.score.passed else " — " + "; ".join(r.score.reasons())
        block.append(f"**Score: {'PASS' if r.score.passed else 'FAIL'}**{why}\n")
    return block


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _stat_row(name: str, values: list[float]) -> str:
    if not values:
        return f"| {name} | – | – | – |"
    return f"| {name} | {sc.percentile(values, 50):.0f} | {sc.percentile(values, 95):.0f} | {max(values):.0f} |"


def latency_rows(turns: list[Turn]) -> list[str]:
    """p50/p95/max per stage in ms. `other` = prompt building, guard, formatting and state writes."""
    total = [t.seconds * 1000 for t in turns]
    stats = [getattr(t.answer, "stats", None) for t in turns]
    if not all(stats):
        return [_stat_row("total", total)]
    other = [max(ms - s.embed_ms - s.retrieve_ms - s.llm_ms, 0.0) for ms, s in zip(total, stats)]
    return [
        _stat_row("embed (query)", [s.embed_ms for s in stats]),
        _stat_row("retrieve (filter + rank)", [s.retrieve_ms for s in stats]),
        _stat_row("llm (all calls)", [s.llm_ms for s in stats]),
        _stat_row("other", other),
        _stat_row("**total**", total),
    ]


def usage_lines(turns: list[Turn]) -> list[str]:
    stats = [s for s in (getattr(t.answer, "stats", None) for t in turns) if s]
    if not stats:
        return []
    prompt = [s.prompt_tokens for s in stats if s.prompt_tokens is not None]
    completion = [s.completion_tokens for s in stats if s.completion_tokens is not None]
    models = Counter(s.model for s in stats if s.model)
    upstreams = Counter(getattr(s, "upstream", "") for s in stats if getattr(s, "upstream", ""))
    tokens = (f"prompt p50 {sc.percentile(prompt, 50):.0f} / p95 {sc.percentile(prompt, 95):.0f}, "
              f"completion p50 {sc.percentile(completion, 50):.0f} / p95 {sc.percentile(completion, 95):.0f}"
              if prompt and completion else "not reported by the API")
    return [
        f"- Tokens per answer: {tokens}.",
        f"- Model returned by the API: {', '.join(f'`{m}` ({n})' for m, n in models.most_common()) or 'not reported'}.",
        *([f"- Served by (OpenRouter upstream): {', '.join(f'{u} ({n})' for u, n in upstreams.most_common())}."]
          if upstreams else []),
        f"- LLM calls: {sum(s.llm_calls for s in stats)} for {len(stats)} answers"
        f" ({sum(s.llm_calls > 1 for s in stats)} with a guard retry); HTTP retries: {sum(s.retries for s in stats)}.",
        "",
    ]


def score_report(title: str, results: list[Result], warmup: float) -> list[str]:
    scores = [r.score for r in results]
    turns = [t for r in results for t in r.turns]  # scored answers
    every = [t for r in results for t in r.discarded + r.turns]  # also re-asked attempts: latency, errors, guard
    personas = [t.persona for t in turns]
    n, passed = len(scores), sum(s.passed for s in scores)
    words = [p.words for p in personas]

    def over(attr: str, limit: int) -> str:
        values = [getattr(p, attr) for p in personas]
        return f"max {max(values)}, over the limit: {sum(v > limit for v in values)}"

    guards = Counter(t.answer.guard for t in every)
    errors = sum(not t.answer.ok for t in every)
    reasked = [r.item["id"] for r in results if r.discarded]
    lines = [
        f"# {title}", "",
        f"{date.today()} · {n} questions · {len(turns)} answers · warm-up {warmup:.1f}s", "",
        f"**PASS {passed}/{n} ({passed / n:.0%})** · content fails: {sum(bool(s.content) for s in scores)}"
        f" · persona fails: {sum(bool(s.persona) for s in scores)}"
        f" · LLM errors: {sum(bool(s.errors) for s in scores)}", "",
    ]
    if errors:
        lines += [f"LLM errors (fallback sent): {errors} of {len(every)} answers."
                  + (f" Re-asked once at the end: {', '.join(reasked)}; the scores and transcript use the second"
                     " attempt, latency and error counts include both." if reasked else ""), ""]
    lines += [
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
        "## Latency (ms per answer)", "",
        "| Stage | p50 | p95 | max |", "| --- | ---: | ---: | ---: |",
        *latency_rows(every),
        "",
        *usage_lines(every),
        "## Per question", "",
        "| Id | Result | Why | Words | Seconds |", "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        s = r.score
        result = ("PASS" if s.passed else "**FAIL**") + (" (re-asked)" if r.discarded else "")
        lines.append(f"| {s.id} | {result} | {_cell('; '.join(s.reasons()))} "
                     f"| {', '.join(str(t.persona.words) for t in r.turns)} "
                     f"| {', '.join(f'{t.seconds:.1f}' for t in r.turns)} |")
    lines += ["", "## Transcript", ""]
    for r in results:
        lines += _result_block(r)
    return lines


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", default="")
    p.add_argument("--catalog", choices=sorted(CATALOGS), help="question set + index (see above)")
    p.add_argument("--only", default="", help="comma-separated ids")
    p.add_argument("--out", help=f"also write the transcript (Markdown) to this file (--score: {DEFAULT_SCORE_OUT})")
    p.add_argument("--score", action="store_true", help="machine checks + PASS/FAIL report")
    p.add_argument("--min-pass", type=float, default=0.9, help="--score: exit 1 below this PASS rate")
    p.add_argument("--no-retry", action="store_true", help="--score: do not re-ask items that hit an LLM error")
    args = p.parse_args(argv)
    chroma_path = None
    if args.catalog:
        default_file, env, default_path = CATALOGS[args.catalog]
        args.file = args.file or default_file
        chroma_path = Path(os.environ.get(env, default_path))
    args.file = args.file or "tests/eval/questions.yaml"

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
        if chroma_path is not None:
            settings.chroma_path = chroma_path
        services = build_services(settings)
        t0 = time.monotonic()
        services.warmup()
        warmup = time.monotonic() - t0
        if not services.retriever.is_ready():
            print("retriever not ready (run `python -m pipelines.ingest` first)", file=sys.stderr)
            return 2
        catalog = f", catalog {args.catalog}" if args.catalog else ""
        title = f"Eval answers ({services.llm.name}: {services.llm.model}, top_k={services.orchestrator.top_k}{catalog})"
        orch, store = services.orchestrator, services.store

        def ask(item: dict, customer: str) -> list[Turn]:
            turns, asked = [], []
            for q in item.get("turns") or [item["question"]]:
                t = time.monotonic()
                answer = orch.answer(customer, q)
                turn = Turn(q, answer, time.monotonic() - t)
                store.add_message(customer, "user", q)
                store.add_message(customer, "assistant", answer.text)
                asked.append(q)
                if args.score:
                    products = answer.search.products if answer.search else []
                    report = guard.check(answer.text, products, asked)
                    address = address_form(asked, store.get_address(customer))
                    turn.persona = sc.persona(answer.text, report.english, report.promises, address)
                turns.append(turn)
            return turns

        for item in items:
            result = Result(item, ask(item, f"eval-{item['id']}"))
            if args.score:
                result.rescore()
            results.append(result)
            print("\n".join(_result_block(result)), flush=True)
        if args.score and not args.no_retry:
            # a gateway hiccup says nothing about answer quality: ask those items once more, in a new conversation
            for result in results:
                if any(not t.answer.ok for t in result.turns):
                    result.discarded, result.turns = result.turns, ask(result.item, f"eval-{result.item['id']}-retry")
                    result.rescore()
                    print("\n".join(_result_block(result)), flush=True)
        services.shutdown()

    if args.score:
        lines = score_report(title, results, warmup)
        out = args.out or DEFAULT_SCORE_OUT.format(catalog=args.catalog or "custom")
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
