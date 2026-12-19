# V-cute — CLAUDE.md (repo)

Vietnamese RAG chatbot on Facebook Messenger for Hùng Phát (luggage/bags seller).
Goal now: a stable P0 that can run a 1-week live test on one Page. Keep it simple; anything beyond P0 is out of scope.
Task list and progress: `docs/PLAN.md` (update checkboxes as you go).

## Environment (dev = home WSL, since P0.6)
- Home PC, WSL2 Ubuntu, repo at `~/V-cute` (Linux filesystem; never work under `/mnt/c`). Direct internet: PyPI, Docker Hub, Hugging Face, OpenRouter.
- No sudo. `python3-venv` is not installed, so the venv is made with `uv venv --seed --python /usr/bin/python3 .venv` (same Python 3.10 as the Dockerfile). torch: CPU wheel (`--index-url https://download.pytorch.org/whl/cpu`), then `requirements.lock.txt` + `requirements-dev.txt`.
- Docker works from WSL without sudo. Default base image / PyPI; build the CPU image (`TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu`, set in `.env`).
- LLM: **OpenRouter** (`llm.active: openrouter`, model `qwen/qwen3-14b`, thinking off), key in `.env` as `OPENROUTER_API_KEY`. The company GLM gateway is not reachable from home: the `glm` provider stays in `config/models.yaml`, inactive. Never hardcode keys/URLs.
- Embedding model: BAAI/bge-m3 (1024-dim) downloaded to `./models/bge-m3` (`EMBEDDING_MODEL_PATH`); loaded by path, offline at runtime.
- Facebook is not set up yet (next phase) → Messenger is always mocked in dev.
- Product data: real crawl of hungphat-jsc.com when available (`DATA_PATH`), else the fixture `tests/fixtures/sample_products.json`.

### Company dev server (P0–P0.5, offline)
- No direct internet; pip goes through the configured Nexus, Docker images through Harbor (`harbor.vht.vn/proxy-cache/...`).
- LLM: GLM via the OpenAI-compatible gateway (`GLM_BASE_URL`, `GLM_API_KEY`, `LLM_ACTIVE=glm`); see the user-level CLAUDE.md there.
- bge-m3 is on disk; set `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`.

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
- LLM via `llm/factory.py` only; providers in `config/models.yaml` (`active: openrouter|glm|local`; vendor differences only as `extra_body` / `extra_headers` there). LLM timeout ~30s → polite fallback message, never silence.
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
