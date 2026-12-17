"""Print the bot's answers to tests/eval/questions.yaml for manual review (real retriever + real LLM, no Messenger).

    python -m scripts.eval_questions [--file tests/eval/questions.yaml] [--only q01,q26] [--out answers.md]
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import yaml

from app.config import get_settings
from app.logging_setup import setup_logging
from app.services import build_services


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", default="tests/eval/questions.yaml")
    p.add_argument("--only", default="", help="comma-separated ids")
    p.add_argument("--out", help="also write the transcript (Markdown) to this file")
    args = p.parse_args(argv)

    items = yaml.safe_load(Path(args.file).read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]

    settings = get_settings().model_copy()
    setup_logging("WARNING")
    with tempfile.TemporaryDirectory() as tmp:
        settings.state_db_path = Path(tmp) / "eval.db"  # never touch the real conversation state
        services = build_services(settings)
        t0 = time.monotonic()
        services.warmup()
        if not services.retriever.is_ready():
            print("retriever not ready (run `python -m pipelines.ingest` first)", file=sys.stderr)
            return 2
        lines = [f"# Eval answers ({services.llm.name}: {services.llm.model}, top_k={services.orchestrator.top_k})",
                 f"_warm-up {time.monotonic() - t0:.1f}s_", ""]
        orch, store = services.orchestrator, services.store
        for item in items:
            turns = item.get("turns") or [item["question"]]
            customer = f"eval-{item['id']}"
            block = [f"## {item['id']}", f"_Expect: {item.get('expect', '')}_\n"]
            for q in turns:
                t = time.monotonic()
                answer = orch.answer(customer, q)
                store.add_message(customer, "user", q)
                store.add_message(customer, "assistant", answer.text)
                block.append(f"**Khách:** {q}\n")
                search = answer.search
                if search and search.filtered and search.constraints and search.constraints.filters():
                    relaxed = f" (không khớp, nới: {', '.join(search.relaxed)})" if search.relaxed else ""
                    complete = ", đủ hết" if search.complete else ""
                    block.append(f"_Bộ lọc: {search.constraints.describe()}{relaxed}{complete}_\n")
                ids = ", ".join(answer.product_ids)
                block.append(f"**Bot** ({time.monotonic() - t:.1f}s{'' if answer.ok else ', FALLBACK'}; sản phẩm: {ids}):\n")
                block.append(answer.text + "\n")
            lines.extend(block)
            print("\n".join(block), flush=True)
        services.shutdown()
    if args.out:
        Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
