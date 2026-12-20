"""Intent accuracy of the router (rules + model) on the intent fixtures (P1-2).

    python -m scripts.eval_intents [--mode auto|always|off] [--out docs/reports/P1-2-intents.md]

Sets: tests/eval/intents.yaml (synthetic, committed) and tests/eval/local/phase_f_intents.yaml (real Phase F messages,
gitignored; only aggregate numbers are written for it, never the messages).
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import yaml

from app.config import get_settings
from app.logging_setup import setup_logging
from app.services import build_router

SETS = (("synthetic", Path("tests/eval/intents.yaml"), True), ("real Phase F", Path("tests/eval/local/phase_f_intents.yaml"), False))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mode", default="auto", choices=("auto", "always", "off"))
    p.add_argument("--out", default="")
    args = p.parse_args(argv)
    settings = get_settings().model_copy()
    settings.llm_router_mode = args.mode
    setup_logging("WARNING")
    from app.llm.factory import build_llm

    models = settings.models
    router = build_router(settings, models, build_llm(settings, models))
    lines = [f"# Intent eval (router mode `{args.mode}`, model `{getattr(router.llm, 'model', '-')}`)", ""]
    for label, path, show in SETS:
        if not path.exists():
            lines += [f"## {label}: skipped ({path} not present)", ""]
            continue
        items = yaml.safe_load(path.read_text(encoding="utf-8"))
        wrong, llm_calls, ms = [], 0, []
        for item in items:
            shown = ["(sản phẩm vừa gửi)"] if item.get("shown") else []
            t = time.perf_counter()
            u = router.understand(item["text"], topic="vali" if shown else "", shown_names=shown,
                                  has_reference=item.get("ref", False))
            if u.llm_ms:
                llm_calls += 1
                ms.append(u.llm_ms)
            if u.intent not in item["intent"]:
                wrong.append((item["text"], u.intent, item["intent"], u.source))
        n = len(items)
        avg = f"{sum(ms) / len(ms):.0f} ms" if ms else "-"
        lines += [f"## {label}: {n - len(wrong)}/{n} correct ({(n - len(wrong)) / n:.0%})", "",
                  f"Router model called for {llm_calls}/{n} messages (average {avg}).", ""]
        if wrong and show:
            lines += ["| message | got | expected | source |", "|---|---|---|---|"]
            lines += [f"| {t} | {got} | {', '.join(exp)} | {src} |" for t, got, exp, src in wrong]
            lines.append("")
        elif wrong:
            lines += ["Misses (messages not shown: real customer data): "
                      + ", ".join(f"{got} instead of {exp[0]}" for _, got, exp, _ in wrong), ""]
    text = "\n".join(lines)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
