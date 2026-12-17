# V-cute P0 — Implementation plan

Source of truth for scope: `CLAUDE.md` (repo) and `docs/PLAN.md`. This file says *how* each P0 task is
done, which files move or disappear, and what can go wrong. Written 2026-12-17 after reading all code.

## 0. Starting point (what exists today)

| Area | Files | State |
|---|---|---|
| Web server | `server/app.py` | Flask, module-level globals, `sys.path` hacks, processes messages **inside** the webhook request (no ack-first), no signature check, `/test` leaks the verify token. |
| Tunnel | `server/ngrok_setup.py`, `scripts/05_start_facebook_bot.py` | pyngrok + subprocess orchestration of Flask. |
| Messenger | `facebook_bot/api/messenger_api.py`, `facebook_bot/core/bot_handler.py`, `facebook_bot/core/response_formatter.py`, `facebook_bot/config/facebook_config.py` | Send API without retry/splitting; formatter collapses all newlines and does random word swaps ("không"→"hơm", 30% random interjections). |
| RAG | `src/query/rag_engine.py`, `src/query/llama3_client.py`, `src/indexing/*`, `src/embedding/*`, `src/preprocessing/*` | Chroma + MiniLM, `ollama` SDK with a hard-coded Windows `ollama.exe` path, LlamaIndex builder (unused at query time), chunking via LlamaIndex. No conversation history. |
| Pipeline | `scripts/01..04`, `scripts/run_rag_full_pipeline.py` | CSV → documents → chunks → pickle embeddings → Chroma; each script adds `sys.path`. |
| Config | `config/settings.py`, `config/models.yaml`, `config/prompts/*` | Class-level config that reads YAML at import; hard-coded CSV and Windows paths. |
| Crawler | `crawl_data/` | Self-contained, imports `config`, `log_service`, `src.*` as top-level packages (only works with cwd = `crawl_data`). |
| Tests | `testing/*.py`, `crawl_data/tests/*.py` | Manual scripts against a live server/Ollama; no pytest suite. |
| Other | `setup.py`, `notebooks/*.ipynb` (all 0 bytes), `Readme.md` | `setup.py` pins llama-index/pyngrok; notebooks empty. |

The repo was not under git: commit `dc954a8` on `main` is the untouched baseline; all work is on
`refactor/p0`, one commit per task.

Environment facts (dev server `vht-virtual-machine`): Python 3.10.12, 8 CPU, 11 GB RAM, no GPU,
pip via Nexus (`/etc/pip.conf`), Docker 29 + compose v2.29 (needs `sudo` for user `vht`),
bge-m3 unpacked at `models/bge-m3` (`pytorch_model.bin`, loads in ~20 s, ~2.3 GB RSS, dim 1024).
GLM reachable at the model-as-a-service gateway; Facebook is not reachable.

## 1. Cross-cutting decisions

- **Package layout** exactly as `CLAUDE.md` "Target structure", plus three small helpers:
  `app/rag/embedder.py` (bge-m3 wrapper shared by ingest and retriever),
  `app/logging_setup.py` (JSON logs), `app/services.py` (wires store/client/retriever/llm/orchestrator).
- **Run as package** from repo root: `python -m pipelines.ingest`, `python -m scripts.simulate_chat`,
  `gunicorn -c gunicorn.conf.py "app.main:create_app()"`. No `sys.path` edits anywhere.
- **Config**: `app/config.py` `Settings(BaseSettings)` reads env + `.env`; `config/models.yaml` holds
  provider/model/retrieval knobs. URLs and keys only from env (`GLM_BASE_URL`, `GLM_API_KEY`, ...).
- **GLM client uses `requests`, not the `openai` SDK.** The installed SDK (openai 3.x) is built on
  `httpx2`, which the `responses` mock cannot intercept, and we only need one POST to
  `/chat/completions`. Using `requests` for both providers gives one retry/timeout/error path and
  lets every HTTP test use `responses`. `openai` is therefore dropped from `requirements.txt`
  (deviation from PLAN P0-1 list, recorded here).
- **GLM thinking off** by default (`chat_template_kwargs.enable_thinking=false` in `models.yaml`):
  with thinking on the gateway can spend the whole token budget on reasoning and return
  `content: null`; tested 2026-12-17.
- **One document per product, no chunking**: products are short (< 1 KB); chunking added noise
  and needed LlamaIndex.
- **Chroma** collection created with `hnsw:space=cosine`, `anonymized_telemetry=False`, always our
  own embeddings (`embedding_function=None`). Ingest rebuilds the collection from scratch.
- **Per-sender ordering**: `ThreadPoolExecutor` + per-sender FIFO queue guarded by a lock (a plain
  per-sender `Lock` does not guarantee FIFO order). At most one task per sender runs at a time.
- **Dedup** by `mid` with `INSERT OR IGNORE` in SQLite *before* submitting to the executor, so a
  redelivered webhook never produces a second send (survives restarts, unlike an in-memory set).
- **Bot vs admin echoes**: every message we send carries `metadata="vcute_bot"`, which Facebook
  returns in the echo. An echo is ours if `metadata == "vcute_bot"` or `app_id == FB_APP_ID`;
  any other echo is an admin reply from Page Inbox → pause that customer. Works even if
  `FB_APP_ID` is unset.
- **Model loading**: the embedder loads in a background thread at app start, so gunicorn's worker
  boot is not killed by its timeout while bge-m3 loads (~20 s); `/ready` is 503 until loaded.
- **Formatter** keeps only deterministic clean-up (strip Markdown that Messenger does not render,
  bullets, blank lines). The random tone swaps and interjections are removed: they changed facts
  and were not reproducible; the cute tone stays in `config/prompts/system_prompt.txt`.
- **Fixture URLs** use `https://hungphat.example/...` so mock data is never mistaken for real links.

## 2. Tasks

### P0-1 Skeleton & cleanup

Create
- `requirements.txt` (ranges), `requirements-dev.txt` (pytest, responses), `requirements.lock.txt`
  (`pip freeze` of `.venv`), `.env.example`, `pytest.ini` (`testpaths = tests`), new `.gitignore`.
- `app/__init__.py`, `app/config.py`, `app/main.py` (minimal factory + `/health`; webhook comes in P0-3),
  `app/data/schema.py` (`Product`, `load_products()` for fixture JSON, crawler raw JSON and crawler CSV),
  `app/rag/embedder.py`, `pipelines/__init__.py`, `pipelines/ingest.py`.
- `tests/fixtures/sample_products.json` (20 items), `tests/conftest.py` (fake embedder),
  `tests/test_config.py`, `tests/test_schema.py`, `tests/test_ingest.py`.

Move
- `crawl_data/` → `pipelines/crawl/` (whole tree). Imports rewritten mechanically from
  `config` / `log_service` / `src.` to `pipelines.crawl.config` / `pipelines.crawl.log_service` /
  `pipelines.crawl.src.`; `sys.path` lines in its manual test scripts removed. No logic change.
  Run as `python -m pipelines.crawl.run_crawler` (crawler deps stay in `pipelines/crawl/requirements.txt`).
- `facebook_bot/core/response_formatter.py` → `app/channels/messenger/formatter.py` (rewritten in P0-4).
- `config/prompts/*` stay; `config/models.yaml` rewritten.

Merge then delete
- `scripts/01_preprocess_data.py`, `02_generate_embeddings.py`, `03_build_index.py`,
  `src/preprocessing/*`, `src/embedding/*`, `src/indexing/chroma_indexer.py` → `pipelines/ingest.py`
  + `app/data/schema.py` (document text) + `app/rag/embedder.py`.

Delete (replaced later in P0 or obsolete)
- `server/ngrok_setup.py`, `scripts/05_start_facebook_bot.py`, `scripts/run_rag_full_pipeline.py`,
  `src/indexing/llamaindex_builder.py`, `src/preprocessing/chunking.py`, `config/settings.py`, `setup.py`,
  `notebooks/` (empty files), `testing/` (manual scripts against old code).
- `server/app.py`, `facebook_bot/*`, `src/query/*`, `scripts/04_test_rag.py`, `scripts/06_test_facebook_webhook.py`:
  their logic moves into `app/` in P0-2..P0-4. They are removed in P0-1 already because they import
  the deleted modules and cannot run anyway; the old code stays readable in the baseline commit.

Done when: `python -m pipelines.ingest` builds the index from the fixture with real bge-m3;
`pytest -q` passes (tests use a deterministic fake embedder; a real-model test runs only with
`RUN_MODEL_TESTS=1`).

Risks: torch from Nexus is the CUDA build (+ ~3 GB nvidia wheels) — fine for dev, heavy for the image
(see P0-5). Crawler package imports untested beyond `import` (needs bs4/lxml which are not in the app venv).

### P0-2 LLM layer

- `app/llm/base.py`: `LLMClient` ABC (`name`, `chat(messages) -> str`, `ping() -> bool`),
  `LLMError` (`provider`, `kind`), `LLMTimeout(LLMError)`.
- `app/llm/openai_compat.py`: POST `{base}/chat/completions`; timeout per attempt from YAML (30 s);
  retry once on timeout/connection error/429/5xx; empty `content` → `LLMError(kind="empty")`;
  `ping()` = GET `{base}/models`.
- `app/llm/ollama.py`: POST `{base}/api/chat` (`stream=false`), same retry policy; `ping()` = GET `/api/tags`.
- `app/llm/factory.py`: `build_llm(settings, models_cfg, name=None)`; provider chosen by
  `LLM_ACTIVE` env or `llm.active` in `config/models.yaml` (`glm|local`).
- `scripts/llm_smoke.py`: one real call, prints the answer.
- Tests: `tests/test_llm.py` with `responses` (success, retry then success, timeout twice → `LLMTimeout`,
  500 twice → `LLMError`, empty content, ollama format, factory selection, missing env → clear error).

Done when: tests pass; `python -m scripts.llm_smoke` returns Vietnamese text from GLM.
Risk: gateway latency 2–15 s; worst case 2 × 30 s before the fallback message.

### P0-3 Webhook & state

- `app/core/state_store.py`: SQLite, WAL, `busy_timeout`, one connection + lock. Tables
  `messages(id, sender, role, text, ts)`, `senders(sender, bot_enabled, paused_until)`,
  `processed_mids(mid, ts)`. API: `mark_processed(mid) -> bool`, `add_message`, `recent_history`,
  `get_sender`, `set_bot_enabled`, `pause_until`, `resume`, `prune_mids`.
- `app/channels/messenger/events.py`: parse raw webhook JSON into typed `IncomingEvent`
  (text, quick_reply, postback, attachment, echo, other).
- `app/channels/messenger/webhook.py`: blueprint — GET verify; POST: HMAC-SHA256 of the raw body with
  `FB_APP_SECRET` (403 on missing/bad signature or missing secret), parse, dedup by `mid`, submit to
  `SenderDispatcher`, return 200 at once.
- `app/core/dispatcher.py`: `SenderDispatcher` (executor + per-sender FIFO), `wait_idle()` for tests,
  `shutdown(wait=True)` for SIGTERM.
- `app/channels/messenger/client.py`: Send API (`/{version}/me/messages`), retry 429/5xx/connection with
  backoff (3 attempts), split > 2000 chars on paragraph/sentence/word boundaries, typing on/off,
  `metadata="vcute_bot"`, quick replies on the last chunk only.
- Fixtures `tests/fixtures/fb_payloads/`: `text.json`, `postback.json`, `attachment.json`,
  `duplicate_mid.json`, `echo_admin.json`, `bad_signature.json`.
- Tests: `test_state_store.py`, `test_webhook.py`, `test_client.py` (Send API mocked with `responses`).

Done when: all fixtures covered; duplicate `mid` → exactly one Send API message call.

### P0-4 Conversation, commands, handoff

- `app/core/commands.py`: normalise (lower, `unidecode`, strip punctuation); "gặp nhân viên" (+ variants)
  → HANDOFF, "dừng bot"/"tắt bot" → BOT_OFF, "bật bot" → BOT_ON; admin echo `#bot on` → resume.
- `app/rag/retriever.py` (interface + `RetrievedProduct`), `app/rag/chroma_retriever.py`,
  `app/rag/prompt_builder.py` (system prompt + product context + last N turns + question, using
  `config/prompts/system_prompt.txt` and `[PRODUCT_RECOMMENDATION]` in `query_templates.txt`).
- `app/channels/messenger/formatter.py` (clean-up only, see decisions).
- `app/core/orchestrator.py`: command → paused/disabled → typing → retrieve (query = previous user turn +
  current text when history exists) → LLM (fallback text on `LLMError`) → format → send → persist.
  Postback payloads `GET_STARTED`, `HANDOFF`, `VALI_20`, `BALO_LAPTOP`, `TUI_XACH`, `GIA_RE`.
  Attachment-only → ask for text. Admin echo → pause `HANDOFF_PAUSE_MINUTES`.
- `app/services.py` + `app/main.py` wire everything.
- Tests: `test_commands.py`, `test_prompt_builder.py`, `test_formatter.py`, `test_orchestrator.py`
  (end-to-end through the Flask test client, Chroma built from the fixture with the fake embedder,
  fake LLM that answers from the products in its prompt, Send API mocked).

Done when: e2e test shows a product-grounded answer; follow-up uses history; pause/resume flows pass.

### P0-5 Packaging & ops

- `Dockerfile`: `ARG BASE_IMAGE=python:3.10-slim`, `ARG PIP_INDEX_URL`, `ARG PIP_TRUSTED_HOST`,
  installs `requirements.lock.txt`, copies `app/ pipelines/ config/ scripts/ gunicorn.conf.py`, non-root
  user, `PYTHONUTF8=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`. `.dockerignore`.
- `gunicorn.conf.py`: `workers=1`, `threads=8`, `graceful_timeout`, `worker_exit` → drain dispatcher.
- `docker-compose.yml`: `app` (volumes `./models:ro`, `./data`, `./state`, healthcheck on `/health`),
  `ingest` (profile `tools`), `tunnel` (cloudflared, profile `deploy`), `ollama` (profile `local`).
- `/health` (always 200), `/ready` (503 unless index + model + LLM ping, LLM ping cached 60 s);
  JSON logging with hashed sender ids.
- Verify with `sudo docker compose build` (Harbor base image, Nexus pip), `run --rm ingest`, `up -d app`,
  `/ready` 200, signed fake POST accepted (200) and processed in the logs.

Risks: image size (CUDA torch wheels via Nexus, several GB); Harbor proxy path for the base image must be
right; container must reach the GLM gateway.

### P0-6 Local E2E & deploy notes

- `scripts/simulate_chat.py`: starts a mock Send API sink (local HTTP server), signs events with
  `FB_APP_SECRET`, posts them to the running app, prints what the bot would send. `/admin <text>` sends an
  admin echo; `--script file` runs non-interactively.
- `tests/eval/questions.yaml` (~30 Vietnamese questions) + `scripts/eval_questions.py` (prints answers).
- `docs/DEPLOY.md`: env vars, volumes, ingest, tunnel, webhook subscription (`messages`,
  `messaging_postbacks`, `message_echoes`), rollback by image tag.
- Verify: app under gunicorn with `FB_GRAPH_API_URL` → sink; 5-turn script incl. handoff and resume.

## 3. Reports

After each task `docs/reports/P0-X.md` (what was done, files, test commands + results, own decisions,
open items/risks). At the end `docs/reports/SUMMARY.md`.
