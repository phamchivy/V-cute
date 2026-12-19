# V-cute — P0 plan

Work top to bottom. One branch + commit per task. Tick only when its "Done when" passes.
If blocked (missing info, failing infra), write the blocker under the task and stop.

## P0-1 Skeleton & cleanup
- [x] Create `.venv`; new `requirements.txt` (flask, gunicorn, requests, openai, pydantic-settings, pyyaml, python-dotenv, sentence-transformers, torch, chromadb, numpy, pandas, unidecode, regex) and `requirements-dev.txt` (pytest, responses). Drop llama-index, faiss-cpu, ollama SDK, duplicate transformers pin. Freeze to `requirements.lock.txt`.
- [x] Create `app/` layout per CLAUDE.md; move existing code in (git mv where possible); remove `sys.path` hacks; `app/config.py` with pydantic-settings; `.env.example`.
- [x] Move `crawl_data/` → `pipelines/crawl/`; merge scripts 01–03 into `pipelines/ingest.py`.
- [x] Remove `server/ngrok_setup.py`, subprocess orchestration in `scripts/05_*`, LlamaIndex builder.
- [x] `app/data/schema.py` Product model; generate `tests/fixtures/sample_products.json` (~20 realistic Hùng Phát-style items: vali nhựa/vải 20/24/28 inch, balo, túi; fields: id, name, category, size, material, color list, price, features, url).
- Done when: `python -m pipelines.ingest` builds the index from the fixture with bge-m3; `pytest -q` runs.
- Note: `openai` was left out of `requirements.txt` on purpose: the GLM client uses `requests` (see `docs/IMPLEMENTATION_PLAN.md` §1, report `docs/reports/P0-1.md`).

## P0-2 LLM layer
- [x] `llm/base.py`, `openai_compat.py` (GLM), `ollama.py` (HTTP), `factory.py`; providers in `config/models.yaml`.
- [x] Timeout + retry once; typed error → orchestrator fallback message.
- Done when: test with mocked HTTP passes; a manual smoke call to GLM returns Vietnamese text.

## P0-3 Webhook & state
- [x] `state_store.py` (SQLite WAL): tables `messages(sender, role, text, ts)`, `senders(sender, bot_enabled, paused_until)`, `processed_mids(mid, ts)`.
- [x] `webhook.py`: GET verify; POST HMAC check → 403; ack 200 immediately; executor submit; dedup `mid`; per-sender lock.
- [x] `client.py`: Send API with retry (429/5xx), split >2000 chars, typing indicator.
- [x] Fixtures `tests/fixtures/fb_payloads/`: text, postback, attachment, duplicate mid, echo from admin, bad signature.
- Done when: tests cover all fixtures with Send API mocked (`responses`); duplicate mid produces exactly one send.

## P0-4 Conversation, commands, handoff
- [x] `orchestrator.py`: command check → paused/disabled check → RAG (history last 4–6 turns) → format → send → persist.
- [x] `commands.py`: "gặp nhân viên", "dừng bot", "bật bot" (tolerant to no-diacritics/case); admin `#bot on`.
- [x] Echo handling: admin reply pauses sender for `HANDOFF_PAUSE_MINUTES`.
- [x] `rag/retriever.py` interface + `chroma_retriever.py`; `prompt_builder.py` uses existing system prompt/templates.
- Done when: end-to-end test (fake payload → mocked Send API) shows a product-grounded answer; follow-up question uses history; pause/resume flows pass.

## P0-5 Packaging & ops
- [x] Dockerfile (ARG BASE_IMAGE, ARG PIP_INDEX_URL, same python minor as dev, non-root, PYTHONUTF8=1), `.dockerignore`.
- [x] `docker-compose.yml`: `app` (volumes models/ data/ state/, healthcheck), `tunnel` (cloudflared, deploy only), `ingest` (profile tools), `ollama` (profile local).
- [x] `/health`, `/ready`; JSON logging; graceful SIGTERM.
- Done when: `docker compose build` (with Harbor/Nexus args) + `run --rm ingest` + `up app` → `/ready` 200; fake webhook POST to container works.

## P0-6 Local E2E & deploy notes
- [x] Script `scripts/simulate_chat.py`: interactive CLI that sends signed fake webhook events to the running app and prints what would be sent (mock Send API sink).
- [x] ~30 Vietnamese test questions in `tests/eval/questions.yaml` + script printing answers for manual review.
- [x] `docs/DEPLOY.md`: env vars, volumes, ingest, tunnel, Facebook webhook subscription (messages, messaging_postbacks, message_echoes), rollback by image tag.
- Done when: simulate_chat works for a 5-turn conversation incl. handoff; DEPLOY.md complete.

## P1 (not now)
Hybrid search with metadata filters (price/size/category), rerank, eval metrics, harness/agent, observability stack.

# V-cute — P0.5 plan (before first release)

Append to `docs/PLAN.md`. Same rules as P0: one commit per task, pytest green before ticking, report in `docs/reports/P0.5-X.md`.
Goal: answers correct on price / size / colour / category questions, consistent V-Cute persona, measurable eval. No new services.

## P0.5-1 Constraint parsing + filtered retrieval
- [x] `app/rag/query_parser.py`: rule-based (regex + `unidecode`) extraction from the current message (+ previous user turn for follow-ups):
  - price: "dưới 800k", "tầm 1tr5", "2 triệu", "từ 1-2 triệu", "rẻ nhất" → `price_min/price_max/sort`
  - size: "20 inch", "24in", "size 28", "18\"" → `size_inch`
  - colour: normalised list (hồng ⊇ hồng pastel, hồng đào; đen; xanh navy ...) → `colors`
  - category: vali / balo / túi (+ vali nhựa / vali vải) → `category`, `material`
  - features: TSA, laptop, USB, chống sốc → `features`
  - Returns `QueryConstraints` (all optional). Unit tests with ≥ 30 phrasings incl. no-diacritics and typos.
- [x] `app/rag/filtered_retriever.py` (implements `Retriever`): load all products from the index metadata (or `DATA_PATH`) once;
  hard-filter in Python by constraints → rank survivors with bge-m3 similarity → top_k.
  If filters leave 0 items: return the closest items by relaxing one constraint at a time and flag `relaxed=<which>` so the prompt says clearly "không có X, gần nhất là Y".
- [x] Group size variants of one product line (same family/model code) into one context entry listing every size with its own price, dimensions, weight, colours.
- [x] Ingest stores the metadata needed for filtering (price int, size int, category, material, colours list as joined string, features).
- Done when: eval q04 lists Pika 18" 590k and UZO 20" 790k; q29 lists 2103 (Hồng pastel) and UZO (Hồng đào); q06 lists only TSA products.

## P0.5-2 V-Cute persona + output guard
- [x] Rewrite `config/prompts/system_prompt.txt`: V-Cute is a friendly, cute **female shop assistant** of Hùng Phát.
  - Self: "em". Customer: "anh/chị" by default; switch to "bạn" only if the customer uses it. Never "khách iu", "bố mẹ", "V-CUTE nè" in every message.
  - Warm, soft, easy to read: may use "ạ", "nha", "nè", "dạ". No teencode ("zị", "nì", "hem", "thui", "lun", "đóa"), no "hihi" spam, max 2 emoji per message, no English words.
  - ≤ 120 words, max 3 products, each: name – price – 2-3 key points; one link at most; end with one short question.
  - Only facts from context; never claim "all / none / cheapest" unless the context says the list is complete for that filter.
- [x] `max_tokens` lowered to fit ~120 words; keep thinking off.
- [x] `app/rag/answer_guard.py`: every price (đ / k / triệu) and size in the answer must exist in the context products; also flag ASCII English words outside product names. On violation: regenerate once with a correction note; if still bad, send the safe templated answer (product list from context).
- Done when: unit tests for the guard pass; eval answers follow the persona rules (checked by the scorer below).

## P0.5-3 Eval with scoring
- [x] Add ~12 constraint questions to `tests/eval/questions.yaml` (budget, colour, size, category, combos, "rẻ nhất", "nhẹ nhất", none-exists cases).
- [x] Each question gets machine-checkable expectations: `must_mention` (product ids/names), `must_not_mention`, `must_not_claim` (e.g. "không có vali dưới").
- [x] `scripts/eval_questions.py --score`: prints per-question PASS/FAIL + totals, persona checks (word count, emoji count, banned words), latency p50/p95. Output to `docs/reports/P0.5-eval.md`.
- Done when: ≥ 90 % PASS on the fixture; every FAIL explained in the report.

## P0.5-4 Latency visibility
- [x] Log per answer: `embed_ms`, `retrieve_ms`, `llm_ms`, `prompt_tokens`, `completion_tokens` (from API usage if present), `model` as returned by the API, `retries`.
- [x] Summarise p50/p95 per stage in the eval report.

## P0.5-5 Packaging & hand-off
- [x] Dockerfile: `ARG TORCH_INDEX_URL` (empty = default index). When set, install `torch` from it first, then the rest. Move torch out of the main lock into `requirements-torch.txt`. Document both CUDA (default) and CPU builds in `docs/DEPLOY.md`.
- [x] `scripts/export_release.sh`: `git archive` + `git bundle create` of the branch into `WP/vcute-release/` (no `.venv`, `models/`, `data/`, `state/`, `.env`).
- [x] Clean the dev server: stop the container, delete `state/state.db` and the old image `vcute-app:p0-5`.

## P0.5-6 Real data (only when real crawled data is in WP)
- [ ] Ingest the real data; fix `load_products` mapping for any field the crawler produces differently; tests for the mapping.
- [ ] Re-run the scored eval on real data (questions that reference fixture-only products are skipped or rewritten).
- **Skipped (2026-12-17): WP has no real crawled data.** It holds time-series datasets (ETTh/ETTm, electricity, traffic,
  weather, solar_AL), zips of forecasting-model code, `models/` (bge-m3) and `V-cute-ollama-ngrok.zip`, whose
  98 files are crawler code and config only (no JSON/CSV output). Do this task once a crawl output (e.g.
  `hungphat_data_*.json`) is put in WP.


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
- [x] Copy release files from `RELEASE_DIR` to `~/vcute-release/`; `sha256sum -c SHA256SUMS`.
  - `RELEASE_DIR` had no `SHA256SUMS` (only `RELEASE.txt`, the tarball and the bundle). Checked instead: `git bundle verify` OK (head `d90c379` = `RELEASE.txt`), and the tarball content is identical to that commit (`diff -r`). Hashes recorded in `docs/reports/H-1.md`.
- [x] Clone the bundle into `~/V-cute` (directory may already exist and be empty: `git clone <bundle> .`); checkout `refactor/p0`; create branch `p0.6`.
- [x] `git remote set-url origin https://github.com/phamchivy/V-cute.git`; push `refactor/p0` if GitHub auth works (`gh auth status` / ssh), else note it in the report.
  - **Not pushed:** no GitHub credentials on this machine (`gh` not installed, no SSH key, HTTPS asks for a username).
- [x] `.venv` with the default `python3`; install torch **CPU** (`--index-url https://download.pytorch.org/whl/cpu`), then `requirements.lock.txt` + `requirements-dev.txt` (if the lock pins a CUDA torch, install everything else and keep the CPU torch; note it).
  - `python3-venv` is missing and needs sudo → venv made with `uv venv --seed --python /usr/bin/python3` (Python 3.10.12). The lock has no torch (P0.5-5), so torch 2.14.1+cpu stays.
- [x] Download bge-m3: `huggingface-cli download BAAI/bge-m3 --local-dir models/bge-m3 --exclude "onnx/*"`.
  - Small files via `hf download`; the 2.27 GB `pytorch_model.bin` stalled twice on the home link (xet transfer at 1.27 GB), the user downloaded it by hand. SHA256 checked against the Hub (`b5e0ce34…6aad38`).
- [x] `.env` from `.env.example` + values from `SECRETS_FILE`; remove Harbor/Nexus-specific values (BASE_IMAGE, PIP_INDEX_URL, PIP_TRUSTED_HOST) so defaults apply.
- [x] Update repo `CLAUDE.md` "Environment" section: dev now = home WSL with internet, LLM = OpenRouter; keep the offline notes as "company dev server".
- Done when: `pytest -q` passes; `RUN_MODEL_TESTS=1` test passes with local bge-m3.
  - `pytest -q`: 279 passed, 1 skipped. `RUN_MODEL_TESTS=1 pytest tests/test_ingest.py`: 4 passed (checked during P0.6-6).

## H-2 OpenRouter provider
- [x] `config/models.yaml`: provider `openrouter` (type `openai_compat`, base_url `https://openrouter.ai/api/v1`, api key env `OPENROUTER_API_KEY`, model `qwen/qwen3-14b`); `active: openrouter`.
- [x] Generic per-provider `extra_body` (GLM keeps `chat_template_kwargs`; OpenRouter gets `reasoning: {enabled: false}` and optional `provider: {order: [...], allow_fallbacks: true}`) and optional `extra_headers` (`HTTP-Referer`, `X-Title`). No provider-specific code paths.
- [x] Log `model` and OpenRouter `provider` from the response; strip any `<think>...</think>` defensively.
- [x] `ping()` for OpenRouter (GET `/models` or a 1-token call; cached as before).
- [x] Tests with `responses`; `python -m scripts.llm_smoke` returns Vietnamese text.
- Done when: smoke OK; `/ready` 200 with openrouter active.
  - Smoke OK (3.2 s, served by DeepInfra, `reasoning: null`). `/ready`: the `llm` check is true with openrouter; the full 200 needs bge-m3 (H-1 download) and is checked in P0.6-7: **200** in the container (P0.6-7).

## H-3 Real product data
- [x] Check `pipelines/crawl/config/crawl_config.yaml` (target site, delay ≥ 2 s, limits). Install crawler deps into the venv (or a separate venv) and run `python -m pipelines.crawl.run_crawler --mode crawl`, then `--mode process`. Be polite to the site; no parallel hammering.
  - The site moved to WooCommerce: the old listing URL ignores the page number and returned category pages. Discovery now reads `/product-sitemap.xml` (93 Vietnamese product pages, one request each, 2 s apart); the parser reads the site's product block and spec table. `--mode process` had two old bugs (KeyError `size`, `datetime.now`, int64 JSON): fixed.
- [x] Ingest the result (`DATA_PATH=...`). Fix `load_products` mapping where the crawler output differs; add tests with a small real sample saved under `tests/fixtures/real_sample.json` (≤ 10 products).
  - Mapping + full-catalog index checked with the test embedder; the bge-m3 ingest runs with the eval (P0.6-6) once the model download is done. Data copy: `data/input/hungphat_products_20261219.json`.
  - **The site shows no prices** ("Yêu cầu báo giá"): every product is "Giá: liên hệ". Price filters/sorts are dropped on an unpriced catalog and the prompt says prices are not listed (no false "nothing under X").
- [x] Check parser vocabulary against the real catalog: category names, colours (e.g. "ghi", "xanh than", "kem"), sizes written in cm or as "size S/M/L", prices with "đ"/"VNĐ"/"k". Extend `query_parser` + tests.
- [x] Short catalog report: product count per category, price range, sizes, colours, fields missing.

## P0.6-1 Form of address
- [x] Default "anh/chị". Use "anh" or "chị" alone only if the customer identifies themselves (e.g. "anh cần", "chị muốn", "mình là nữ/nam") in this conversation; store it per sender. "bạn" rule from P0.5 stays.
- [x] Guard: if no identification is stored, a standalone "anh"/"chị" addressing the customer (not part of "anh/chị", not inside a product name or a quoted phrase) → deterministic fix to "anh/chị"; tests incl. the eval cases q10, q13, q16, q30, q32, q36.

## P0.6-2 No promises the bot cannot keep
- [x] Prompt: list what V-Cute can do (advise, compare, give price/link from data, hand over to staff) and cannot (send photos, give discounts/better prices, take or hold orders, call, check stock, confirm shipping) unless `shop_info` says otherwise.
- [x] Guard patterns (normalised, no-diacritics too): "gửi ảnh/hình", "báo giá tốt", "giảm giá", "chốt đơn", "đặt hàng giúp", "giữ hàng", "gọi điện", "còn hàng" … → one rewrite with a correction note; then fallback that offers "gặp nhân viên". Tests.

## P0.6-3 Correct comparisons and fit to need
- [x] Compute facts in code from the candidate products: lightest / cheapest / most expensive per size and overall, weight and price differences. Put them in the prompt as a short "Sự thật so sánh" block; prompt rule: comparisons and superlatives must follow this block.
- [x] Guard: superlative or comparative claims ("nhẹ nhất", "rẻ nhất", "nhẹ hơn", "thường nhẹ hơn" …) that contradict the facts → rewrite. Covers eval q07.
- [x] Trip-length hint in the parser: 1–3 ngày → 18–20", 4–7 ngày / 1 tuần → 24", dài ngày / > 7 ngày / du học → 28". Use it as a soft ranking boost (not a hard filter); the first product shown must fit the need. Covers q23.

## P0.6-4 Tone and templates
- [x] Softer cute voice for a friendly female shop assistant: "dạ", "nha", "nè", "ạ" welcome; one light warm phrase allowed; ≤ 2 emoji; still no teencode, no pet names, no English.
- [x] Remove template leaks such as "Dạ khác yêu cầu của anh/chị ở chỗ…" (q40): relaxed-filter wording must read naturally.
- [x] Word limit 130 (guard + eval).

## P0.6-5 Shop info (only if `SHOP_INFO` is given)
- [ ] Copy to `config/shop_info.md`; load into the system prompt as a "Thông tin cửa hàng" section; guard allows numbers that appear there.
  - **Skipped: `SHOP_INFO` was not given.** The loader is in place and inactive: put the file at `config/shop_info.md` (or `SHOP_INFO_PATH`) and restart; it is added to the system prompt, and its amounts and statements (e.g. free shipping) pass the guard. Tested with a temporary file.
- [x] Without it: keep "chưa có thông tin, nhắn gặp nhân viên".

## P0.6-6 Eval
- [x] Keep the 42 fixture questions as a regression set (`--catalog fixture`).
- [x] New real-catalog set (`tests/eval/questions_real.yaml`, ~30 questions) written from the real data if H-3 succeeded; machine checks as in P0.5.
- [x] Add cases for P0.6: unknown gender addressing, promise traps ("gửi ảnh cho mình", "giảm giá được không", "đặt giúp mình 1 cái"), comparison traps (q07-style), trip-length fit (q23-style), and shop-info questions.
- [ ] If `REAL_QUESTIONS` is given: run them and put answers in a "manual review" section (no auto-score).
  - Skipped: `REAL_QUESTIONS` was not given.
- [x] Run both sets with OpenRouter; target ≥ 90 % PASS each; report latency p50/p95 vs the GLM numbers from P0.5 (`docs/reports/P0.6-eval.md`).
  - fixture 51/53 (96 %), real 32/32 (100 %); total p50/p95 5.4/11.3 s and 5.8/10.4 s vs GLM 9.8/15.5 s. Fixes found by the eval (invented warranty/address, missing hand-over, missing prices/links) are in P0.6-6.md.

## P0.6-7 Docker at home + hand-off
- [x] `docker compose build --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu app` with default base image / PyPI; record image size (expect far below the 6.46 GB CUDA image).
  - **2.34 GB** (CPU torch). Docker Desktop's registry access hangs on this PC, so the same Dockerfile was built with the legacy builder from the Docker Hub base image fetched over HTTPS and the PyPI / PyTorch-CPU wheels served from a local index (details in P0.6-7.md).
- [x] `--profile tools run --rm ingest` on the real data (or fixture), `up -d app`, `/ready` 200, `simulate_chat` 5-turn demo OK (mock sink).
  - Real data 190/190; `/ready` 200 after adding `dns:` (Docker Desktop's container DNS fails here); demo: all 5 checks OK.
- [x] Update `docs/DEPLOY.md` (OpenRouter env, CPU build as default for hosts without GPU).
- [x] Commit, push `p0.6` to GitHub if auth works; otherwise `scripts/export_release.sh`.
  - No GitHub credentials → `scripts/export_release.sh ~/vcute-release-p0.6`.
- [x] Clean up: stop the container, delete test `state/state.db`.
