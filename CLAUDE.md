# V-cute — CLAUDE.md (repo)

Vietnamese RAG chatbot on Facebook Messenger for Hùng Phát (luggage/bags seller).
Goal now: a stable P0 that can run a 1-week live test on one Page. Keep it simple; anything beyond P0 is out of scope.
Task list and progress: `docs/PLAN.md` (update checkboxes as you go).

## Environment (dev)
- Dev machine has no direct internet; pip goes through the configured Nexus, Docker images through Harbor (`harbor.vht.vn/proxy-cache/...`). Facebook is NOT reachable from here → Messenger is always mocked in dev.
- Use the machine's default `python3`; create `.venv` in repo root. Pin the same minor version in the Dockerfile.
- LLM: GLM via OpenAI-compatible API — see the user-level CLAUDE.md for how to call it. Never hardcode keys/URLs.
- Embedding model is on disk (BAAI/bge-m3, 1024-dim). Load by path from `EMBEDDING_MODEL_PATH` (default `./models/bge-m3`). Set `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`.
- Product data: use mock fixture `tests/fixtures/sample_products.json` (~20 realistic products). Real data later via `DATA_PATH`.

## Target structure
```
app/
  main.py              Flask app factory (only entrypoint)
  config.py            pydantic-settings: .env + config/models.yaml
  channels/messenger/  webhook.py (verify, HMAC check, ack 200, submit to executor)
                       client.py (Send API, retry 429/5xx, split >2000 chars)
                       formatter.py (from facebook_bot/core/response_formatter.py)
  core/                orchestrator.py (commands → handoff → RAG → send)
                       state_store.py (SQLite WAL: history, bot_enabled, paused_until, processed mids)
                       commands.py
  llm/                 base.py (chat(messages)->str), openai_compat.py, ollama.py, factory.py
  rag/                 retriever.py (interface), chroma_retriever.py, prompt_builder.py
  data/schema.py       Product schema (shared contract with crawler)
pipelines/crawl/       former crawl_data/ (keep logic as is)
pipelines/ingest.py    former scripts 01–03: products → embeddings → Chroma
tests/                 fixtures/sample_products.json, fixtures/fb_payloads/*.json, test_*.py
config/models.yaml, config/prompts/
Dockerfile, docker-compose.yml, .env.example, .dockerignore
```

## Decisions (do not revisit without asking)
- Keep Flask. Gunicorn `-w 1 --threads 8` (single process: in-process executor, per-sender locks, SQLite).
- Webhook: verify `X-Hub-Signature-256` (HMAC SHA256 with `APP_SECRET`) → 403 if bad; always ack 200 fast; process in `ThreadPoolExecutor`; dedup by `mid`; per-`sender_id` lock for ordering.
- LLM via `llm/factory.py` only; providers in `config/models.yaml` (`active: glm|local`). LLM timeout ~30s → polite fallback message, never silence.
- No LlamaIndex, no faiss, no `ollama` SDK. Custom RAG only. Chroma: `anonymized_telemetry=False`, always pass our own embeddings.
- Conversation history: last 4–6 turns into the prompt.
- Bot on/off & handoff (per sender, stored in SQLite):
  - customer "gặp nhân viên" (or quick reply) → pause bot for that sender, tell customer staff will reply
  - customer "dừng bot" / "bật bot" → toggle for that sender
  - `message_echoes` with `is_echo` and `app_id` ≠ our app (admin replied from Page Inbox) → pause for `HANDOFF_PAUSE_MINUTES`; admin sending `#bot on` → resume
- Ingest is a separate job, never automatic on app start. `/health` = alive; `/ready` = 503 unless index loaded + model loaded + LLM reachable.

## Conventions
- UTF-8 everywhere (`PYTHONUTF8=1`); no emoji in logs. Response text to customers may contain emoji.
- Logging: stdlib `logging`, JSON to stdout: `mid`, hashed `sender_id`, `latency_ms`, `llm_provider`, retrieved product ids. Never log secrets.
- Config only via env/.env and `config/models.yaml`; no hardcoded paths, URLs, registries. Dockerfile takes `ARG BASE_IMAGE`, `ARG PIP_INDEX_URL` (defaults: Docker Hub / PyPI).
- Image contains code only; `models/`, `data/`, `state/` are volumes. Non-root user. Graceful SIGTERM (drain executor).
- No `sys.path` hacks; run as package (`python -m ...`).
- One branch + commit per PLAN task; tests must pass before ticking a box.

## Commands
```
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pipelines.ingest            # build index from DATA_PATH
pytest -q
gunicorn -w 1 --threads 8 -b 0.0.0.0:8000 "app.main:create_app()"
docker compose up -d                  # app (+ tunnel at deploy)
docker compose run --rm ingest
```
