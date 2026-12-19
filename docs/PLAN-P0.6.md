# V-cute — P0.6 plan (home setup + answer quality before Facebook test)

Fill in before handing over:
- `RELEASE_DIR` = folder holding the 3 release files (e.g. `/mnt/c/Users/<you>/Downloads/vcute-release`)
- `SECRETS_FILE` = file with `OPENROUTER_API_KEY=...` (e.g. `~/vcute-secrets.env`)
- Optional: `SHOP_INFO` = `shop_info.md` (warranty, returns, shipping, hotline, address, promotions)
- Optional: `REAL_QUESTIONS` = `real_questions.txt` (real customer messages, one per line, no names)

Rules (same as before): one commit per task, `pytest -q` green before ticking, report in `docs/reports/P0.6-X.md`,
update `docs/reports/SUMMARY.md` at the end. Never print or commit secrets. Do not touch Facebook setup (next phase).
If blocked: write the reason under the task in `docs/PLAN.md`, skip it, continue.

## Environment (new)
- Home PC, **WSL2 Ubuntu**, repo at `~/V-cute` (Linux filesystem, never work under `/mnt/c`). Internet available (PyPI, Docker Hub, Hugging Face, OpenRouter).
- Docker works from WSL without sudo. Do not run sudo; if something needs it, stop and ask.
- LLM: **OpenRouter**, model `qwen/qwen3-14b`, thinking off. The company GLM gateway is NOT reachable here; keep the `glm` provider in config but inactive.

## H-1 Home setup
- [ ] Copy release files from `RELEASE_DIR` to `~/vcute-release/`; `sha256sum -c SHA256SUMS`.
- [ ] Clone the bundle into `~/V-cute` (directory may already exist and be empty: `git clone <bundle> .`); checkout `refactor/p0`; create branch `p0.6`.
- [ ] `git remote set-url origin https://github.com/phamchivy/V-cute.git`; push `refactor/p0` if GitHub auth works (`gh auth status` / ssh), else note it in the report.
- [ ] `.venv` with the default `python3`; install torch **CPU** (`--index-url https://download.pytorch.org/whl/cpu`), then `requirements.lock.txt` + `requirements-dev.txt` (if the lock pins a CUDA torch, install everything else and keep the CPU torch; note it).
- [ ] Download bge-m3: `huggingface-cli download BAAI/bge-m3 --local-dir models/bge-m3 --exclude "onnx/*"`.
- [ ] `.env` from `.env.example` + values from `SECRETS_FILE`; remove Harbor/Nexus-specific values (BASE_IMAGE, PIP_INDEX_URL, PIP_TRUSTED_HOST) so defaults apply.
- [ ] Update repo `CLAUDE.md` "Environment" section: dev now = home WSL with internet, LLM = OpenRouter; keep the offline notes as "company dev server".
- Done when: `pytest -q` passes; `RUN_MODEL_TESTS=1` test passes with local bge-m3.

## H-2 OpenRouter provider
- [ ] `config/models.yaml`: provider `openrouter` (type `openai_compat`, base_url `https://openrouter.ai/api/v1`, api key env `OPENROUTER_API_KEY`, model `qwen/qwen3-14b`); `active: openrouter`.
- [ ] Generic per-provider `extra_body` (GLM keeps `chat_template_kwargs`; OpenRouter gets `reasoning: {enabled: false}` and optional `provider: {order: [...], allow_fallbacks: true}`) and optional `extra_headers` (`HTTP-Referer`, `X-Title`). No provider-specific code paths.
- [ ] Log `model` and OpenRouter `provider` from the response; strip any `<think>...</think>` defensively.
- [ ] `ping()` for OpenRouter (GET `/models` or a 1-token call; cached as before).
- [ ] Tests with `responses`; `python -m scripts.llm_smoke` returns Vietnamese text.
- Done when: smoke OK; `/ready` 200 with openrouter active.

## H-3 Real product data
- [ ] Check `pipelines/crawl/config/crawl_config.yaml` (target site, delay ≥ 2 s, limits). Install crawler deps into the venv (or a separate venv) and run `python -m pipelines.crawl.run_crawler --mode crawl`, then `--mode process`. Be polite to the site; no parallel hammering.
- [ ] Ingest the result (`DATA_PATH=...`). Fix `load_products` mapping where the crawler output differs; add tests with a small real sample saved under `tests/fixtures/real_sample.json` (≤ 10 products).
- [ ] Check parser vocabulary against the real catalog: category names, colours (e.g. "ghi", "xanh than", "kem"), sizes written in cm or as "size S/M/L", prices with "đ"/"VNĐ"/"k". Extend `query_parser` + tests.
- [ ] Short catalog report: product count per category, price range, sizes, colours, fields missing.
- If the crawl fails (site down/changed): report what failed, continue P0.6 on the fixture.

## P0.6-1 Form of address
- [ ] Default "anh/chị". Use "anh" or "chị" alone only if the customer identifies themselves (e.g. "anh cần", "chị muốn", "mình là nữ/nam") in this conversation; store it per sender. "bạn" rule from P0.5 stays.
- [ ] Guard: if no identification is stored, a standalone "anh"/"chị" addressing the customer (not part of "anh/chị", not inside a product name or a quoted phrase) → deterministic fix to "anh/chị"; tests incl. the eval cases q10, q13, q16, q30, q32, q36.

## P0.6-2 No promises the bot cannot keep
- [ ] Prompt: list what V-Cute can do (advise, compare, give price/link from data, hand over to staff) and cannot (send photos, give discounts/better prices, take or hold orders, call, check stock, confirm shipping) unless `shop_info` says otherwise.
- [ ] Guard patterns (normalised, no-diacritics too): "gửi ảnh/hình", "báo giá tốt", "giảm giá", "chốt đơn", "đặt hàng giúp", "giữ hàng", "gọi điện", "còn hàng" … → one rewrite with a correction note; then fallback that offers "gặp nhân viên". Tests.

## P0.6-3 Correct comparisons and fit to need
- [ ] Compute facts in code from the candidate products: lightest / cheapest / most expensive per size and overall, weight and price differences. Put them in the prompt as a short "Sự thật so sánh" block; prompt rule: comparisons and superlatives must follow this block.
- [ ] Guard: superlative or comparative claims ("nhẹ nhất", "rẻ nhất", "nhẹ hơn", "thường nhẹ hơn" …) that contradict the facts → rewrite. Covers eval q07.
- [ ] Trip-length hint in the parser: 1–3 ngày → 18–20", 4–7 ngày / 1 tuần → 24", dài ngày / > 7 ngày / du học → 28". Use it as a soft ranking boost (not a hard filter); the first product shown must fit the need. Covers q23.

## P0.6-4 Tone and templates
- [ ] Softer cute voice for a friendly female shop assistant: "dạ", "nha", "nè", "ạ" welcome; one light warm phrase allowed; ≤ 2 emoji; still no teencode, no pet names, no English.
- [ ] Remove template leaks such as "Dạ khác yêu cầu của anh/chị ở chỗ…" (q40): relaxed-filter wording must read naturally.
- [ ] Word limit 130 (guard + eval).

## P0.6-5 Shop info (only if `SHOP_INFO` is given)
- [ ] Copy to `config/shop_info.md`; load into the system prompt as a "Thông tin cửa hàng" section; guard allows numbers that appear there.
- [ ] Without it: keep "chưa có thông tin, nhắn gặp nhân viên".

## P0.6-6 Eval
- [ ] Keep the 42 fixture questions as a regression set (`--catalog fixture`).
- [ ] New real-catalog set (`tests/eval/questions_real.yaml`, ~30 questions) written from the real data if H-3 succeeded; machine checks as in P0.5.
- [ ] Add cases for P0.6: unknown gender addressing, promise traps ("gửi ảnh cho mình", "giảm giá được không", "đặt giúp mình 1 cái"), comparison traps (q07-style), trip-length fit (q23-style), and shop-info questions.
- [ ] If `REAL_QUESTIONS` is given: run them and put answers in a "manual review" section (no auto-score).
- [ ] Run both sets with OpenRouter; target ≥ 90 % PASS each; report latency p50/p95 vs the GLM numbers from P0.5 (`docs/reports/P0.6-eval.md`).

## P0.6-7 Docker at home + hand-off
- [ ] `docker compose build --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu app` with default base image / PyPI; record image size (expect far below the 6.46 GB CUDA image).
- [ ] `--profile tools run --rm ingest` on the real data (or fixture), `up -d app`, `/ready` 200, `simulate_chat` 5-turn demo OK (mock sink).
- [ ] Update `docs/DEPLOY.md` (OpenRouter env, CPU build as default for hosts without GPU).
- [ ] Commit, push `p0.6` to GitHub if auth works; otherwise `scripts/export_release.sh`.
- [ ] Clean up: stop the container, delete test `state/state.db`.
