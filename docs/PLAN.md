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
- [ ] `llm/base.py`, `openai_compat.py` (GLM), `ollama.py` (HTTP), `factory.py`; providers in `config/models.yaml`.
- [ ] Timeout + retry once; typed error → orchestrator fallback message.
- Done when: test with mocked HTTP passes; a manual smoke call to GLM returns Vietnamese text.

## P0-3 Webhook & state
- [ ] `state_store.py` (SQLite WAL): tables `messages(sender, role, text, ts)`, `senders(sender, bot_enabled, paused_until)`, `processed_mids(mid, ts)`.
- [ ] `webhook.py`: GET verify; POST HMAC check → 403; ack 200 immediately; executor submit; dedup `mid`; per-sender lock.
- [ ] `client.py`: Send API with retry (429/5xx), split >2000 chars, typing indicator.
- [ ] Fixtures `tests/fixtures/fb_payloads/`: text, postback, attachment, duplicate mid, echo from admin, bad signature.
- Done when: tests cover all fixtures with Send API mocked (`responses`); duplicate mid produces exactly one send.

## P0-4 Conversation, commands, handoff
- [ ] `orchestrator.py`: command check → paused/disabled check → RAG (history last 4–6 turns) → format → send → persist.
- [ ] `commands.py`: "gặp nhân viên", "dừng bot", "bật bot" (tolerant to no-diacritics/case); admin `#bot on`.
- [ ] Echo handling: admin reply pauses sender for `HANDOFF_PAUSE_MINUTES`.
- [ ] `rag/retriever.py` interface + `chroma_retriever.py`; `prompt_builder.py` uses existing system prompt/templates.
- Done when: end-to-end test (fake payload → mocked Send API) shows a product-grounded answer; follow-up question uses history; pause/resume flows pass.

## P0-5 Packaging & ops
- [ ] Dockerfile (ARG BASE_IMAGE, ARG PIP_INDEX_URL, same python minor as dev, non-root, PYTHONUTF8=1), `.dockerignore`.
- [ ] `docker-compose.yml`: `app` (volumes models/ data/ state/, healthcheck), `tunnel` (cloudflared, deploy only), `ingest` (profile tools), `ollama` (profile local).
- [ ] `/health`, `/ready`; JSON logging; graceful SIGTERM.
- Done when: `docker compose build` (with Harbor/Nexus args) + `run --rm ingest` + `up app` → `/ready` 200; fake webhook POST to container works.

## P0-6 Local E2E & deploy notes
- [ ] Script `scripts/simulate_chat.py`: interactive CLI that sends signed fake webhook events to the running app and prints what would be sent (mock Send API sink).
- [ ] ~30 Vietnamese test questions in `tests/eval/questions.yaml` + script printing answers for manual review.
- [ ] `docs/DEPLOY.md`: env vars, volumes, ingest, tunnel, Facebook webhook subscription (messages, messaging_postbacks, message_echoes), rollback by image tag.
- Done when: simulate_chat works for a 5-turn conversation incl. handoff; DEPLOY.md complete.

## P1 (not now)
Hybrid search with metadata filters (price/size/category), rerank, eval metrics, harness/agent, observability stack.
