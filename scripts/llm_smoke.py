"""Manual smoke test: one real call to the active LLM provider.

    python -m scripts.llm_smoke ["câu hỏi"]
"""
from __future__ import annotations

import sys
import time

from app.config import get_settings
from app.llm.base import LLMError
from app.llm.factory import build_llm

DEFAULT_QUESTION = "Chào bạn! Vali 20 inch thường dùng cho chuyến đi mấy ngày? Trả lời ngắn gọn bằng tiếng Việt."


def main(argv: list[str]) -> int:
    llm = build_llm(get_settings())
    question = argv[0] if argv else DEFAULT_QUESTION
    print(f"provider={llm.name} model={llm.model} ping={llm.ping()}")
    t0 = time.monotonic()
    try:
        completion = llm.complete([
            {"role": "system", "content": "Bạn là trợ lý tư vấn vali, balo của Hùng Phát. Trả lời bằng tiếng Việt."},
            {"role": "user", "content": question},
        ])
    except LLMError as exc:
        print(f"ERROR after {time.monotonic() - t0:.1f}s: {exc}")
        return 1
    served = f" served_model={completion.model}" + (f" upstream={completion.upstream}" if completion.upstream else "")
    print(f"latency={time.monotonic() - t0:.1f}s{served}\n{completion.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
