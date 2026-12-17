# P0 summary

Branch `refactor/p0` in `/home/vht/phamchivy/V-cute`: 9 commits on top of `main` (`dc954a8`), **not pushed**.
Each task has its own report in `docs/reports/`. The plan is in `docs/IMPLEMENTATION_PLAN.md`.
The repo `CLAUDE.md` is a copy of `WP/Claude_V-cute.md`.

## Task status

| Task | Status | Commit | Evidence |
|---|---|---|---|
| docs | done | `cb75844`, `05ea04b`, summary | `CLAUDE.md`, `docs/PLAN.md`, `docs/IMPLEMENTATION_PLAN.md` |
| P0-1 Skeleton & cleanup | done | `d63df94` | `app/` layout, `pipelines/`, lock file; ingest of 20 fixture products with real bge-m3 (40 s, 2.66 GB RSS) |
| P0-2 LLM layer | done | `faf2503` | GLM (OpenAI-compatible, thinking off) + Ollama; smoke call returns Vietnamese text in 2.6 s |
| P0-3 Webhook & state | done | `f9b046a` | HMAC, dedup, per-sender FIFO, SQLite WAL, Send API retry/split; all payload fixtures tested |
| P0-4 Conversation & handoff | done | `b163085` | commands, pause/resume, admin echo, history; e2e tests + manual run with real model |
| P0-5 Packaging & ops | done | `b2f3be3` | image built with Harbor/Nexus, ingest in container, `/ready` 200, signed POST 200 / bad 403, graceful drain |
| P0-6 E2E & deploy notes | done | `e8e52ce` | 5-turn demo `OK` against the container; 30-question eval reviewed; `docs/DEPLOY.md` |

`pytest -q`: **121 passed, 1 skipped**. The skipped test is the real-model test; `RUN_MODEL_TESTS=1` runs it, and it passed in P0-1. Nothing was blocked; no blocker notes in `PLAN.md`.

## How it works (one paragraph)

1. Meta sends `POST /webhook`. The app checks the `X-Hub-Signature-256` HMAC (wrong: 403), drops duplicate `mid`s (SQLite), queues the event in the customer's own FIFO queue and acks 200 at once.
2. A worker thread then runs the orchestrator:
   - commands ("gặp nhân viên", "dừng bot", "bật bot", admin `#bot on`)
   - paused or disabled: stay silent
   - Chroma search (bge-m3, top 6)
   - prompt with the last 5 turns
   - GLM; any error gives a polite fallback
   - Markdown clean-up
   - Send API
   - the turn is saved
3. Any Page Inbox reply (an echo without our `vcute_bot` metadata) pauses the bot for that customer for `HANDOFF_PAUSE_MINUTES`.

## How to run

All commands run from the repo root.

### Dev environment (venv)

```sh
python3 -m venv .venv && . .venv/bin/activate      # Python 3.10
pip install -r requirements.lock.txt -r requirements-dev.txt   # pip goes through the Nexus mirror
cp .env.example .env && chmod 600 .env              # FB_*, GLM_BASE_URL (with /v1), GLM_API_KEY, ...
mkdir -p models   # put the bge-m3 files in models/bge-m3/ (config.json, pytorch_model.bin, tokenizer ...)
python -m pytest -q                                 # fakes only, ~25 s
RUN_MODEL_TESTS=1 python -m pytest -q               # + real bge-m3 test
python -m scripts.llm_smoke                         # one real GLM call + ping
```

### Ingest (build the index)

```sh
python -m pipelines.ingest                          # DATA_PATH (default: tests/fixtures/sample_products.json) -> data/chroma
DATA_PATH=/path/all_products_x.json python -m pipelines.ingest   # real data: Product JSON, crawler JSON or CSV
```

Restart the app after every ingest.

### Gunicorn on the host

```sh
gunicorn -c gunicorn.conf.py "app.main:create_app()"         # 0.0.0.0:8000, 1 worker x 8 threads
GUNICORN_BIND=0.0.0.0:8011 gunicorn -c gunicorn.conf.py "app.main:create_app()"   # other port
curl localhost:8000/health; curl localhost:8000/ready          # ready ~20 s after start (model load)
```

### Docker compose

On the dev server, `vht` needs `sudo` for docker.

```sh
# .env: APP_TAG, APP_PORT, APP_UID/APP_GID (id -u / id -g), BASE_IMAGE, PIP_INDEX_URL, PIP_TRUSTED_HOST
mkdir -p data state
docker compose build app
docker compose --profile tools run --rm ingest      # INGEST_INPUT_DIR / INGEST_INPUT_FILE choose the data
docker compose up -d app
docker compose --profile deploy up -d               # app + cloudflared tunnel (needs CLOUDFLARE_TUNNEL_TOKEN)
docker compose logs -f app                          # JSON lines
APP_TAG=<previous> docker compose up -d app         # rollback
```

### Simulator and eval (no Facebook needed)

```sh
# the app must send to the mock sink: FB_GRAPH_API_URL=http://127.0.0.1:8099 (host) or http://host.docker.internal:8099 (container)
python -m scripts.simulate_chat --app-url http://127.0.0.1:8000                         # interactive
python -m scripts.simulate_chat --app-url http://127.0.0.1:8000 --script scripts/demo_chat.txt   # exit 0 = OK
python -m scripts.eval_questions --out /tmp/eval.md          # 30 questions, real model + GLM, ~10-20 min
python -m scripts.eval_questions --only q04,q29              # a subset
```

Details for operators are in `docs/DEPLOY.md`.

## What you need to do to deploy

1. **Meta app**:
   - Messenger product, link the Page.
   - Fill in `FB_PAGE_ACCESS_TOKEN`, `FB_APP_SECRET`, `FB_APP_ID`, and your own random `FB_VERIFY_TOKEN`.
2. **App Review / Live mode**: `pages_messaging` (and `pages_manage_metadata`). In Development mode only app admins, developers and testers can chat with the bot. **Start this early: review takes days.**
3. **Webhook**:
   - Callback `https://<tunnel-hostname>/webhook` with the verify token.
   - Subscribe the Page to **`messages`, `messaging_postbacks`, `message_echoes`** (echoes are needed for the admin handoff).
4. **Turn off Page automations** (instant reply, away message, FAQ, other inbox apps). Their messages pause the bot.
5. **Cloudflare tunnel**: create it, put the token in `CLOUDFLARE_TUNNEL_TOKEN`, public hostname → `http://app:8000`.
6. **Real product data**:
   - Run the crawler, or export the data to the `Product` JSON.
   - Set `INGEST_INPUT_DIR` / `INGEST_INPUT_FILE`.
   - Run `ingest`, then `docker compose restart app`.
   - **Re-run the eval** on the real data and review it with the shop.
7. **`.env` on the target host**:
   - real FB values
   - `GLM_API_KEY`
   - a random `LOG_HASH_SALT`
   - **no mock `FB_GRAPH_API_URL`**
   - `APP_UID`/`APP_GID` owning `./data` and `./state`
   - a unique `APP_TAG` per release (git sha)
8. Host resources: ~10 GB disk per image, ~3 GB RAM for the app (+ ~3 GB during ingest), and network access to the LLM gateway, `graph.facebook.com` and Cloudflare.
9. Tell the staff how the handoff works:
   - Their reply pauses the bot for that customer for `HANDOFF_PAUSE_MINUTES` (default 60).
   - `#bot on` hands back; the customer sees that message.
10. Optional: a Get Started button (payload `GET_STARTED`) via the Messenger Profile API. Lower `temperature`, or tone down `system_prompt.txt`, if the shop wants fewer emoji.

## Decisions I took without asking

Details are in each report.

- **No `openai` package**: the GLM client is a small `requests` client. GLM thinking is turned off: it only added latency, and the answer was sometimes empty.
- **Retrieval**:
  - Our own bge-m3 embeddings, Chroma cosine, one document per product.
  - `top_k` 4 → 6: with 4, the 20-inch TSA suitcases were missed.
  - A follow-up query also uses the previous user message.
- **Formatter**: deterministic Markdown clean-up only. The old random tone and word swaps were removed.
- **Handoff and commands**:
  - "gặp nhân viên" pauses (same timer as an admin reply).
  - Messages received during a pause are stored but not answered.
  - Staff turns go to the LLM labelled as staff messages; otherwise the bot took over the staff persona.
- **Prompt**: grounding rules were added. In particular, the retrieved list is not the whole stock, so no "all…" or "none…" claims.
- **Runtime**: 1 gunicorn worker × 8 threads (one bge-m3 copy), and the event queue is drained on SIGTERM.
- **Docker**: model and index are volumes; the image runs as non-root with `HOME=/tmp`.
- **Dev server**:
  - The app runs on port **8010**: port 8000 there belongs to another service, which I did not touch.
  - Mock URLs are `hungphat.example`.

## Main risks / next steps (P1)

- **Retrieval misses constraint questions.** Price limits ("dưới 800k") and colours are not filtered. Eval q04 and q29 missed products that exist. Next: metadata filters, hybrid search or a reranker.
- **LLM output quality**:
  - Occasional English words, typos, a dropped number.
  - Latency 5-18 s per answer.
  - The model id `glm-4.7-cc` is served by GLM 5.3 on the gateway and can change under us.
- **Image is 6.46 GB** (CUDA torch wheels). A CPU-only torch would save ~4 GB.
- **Durability**:
  - Events still queued at a hard kill are lost (they were already acked).
  - `processed_mids` is never pruned (tiny for a 1-week test).
- **Pausing**: any echo without our metadata pauses the bot, including Page automations (deploy step 4).

## State left on the dev server (`vht-virtual-machine`)

- **Container**: `vcute-app-1` running image `vcute-app:p0-6` on port 8010.
  - It uses the server `.env`: dev placeholder FB values, real GLM key, `FB_GRAPH_API_URL` pointing at the mock sink.
  - Stop it with `sudo docker compose down`.
- **Images**: `vcute-app:p0-5` and `vcute-app:p0-6`, 6.46 GB each. Delete the older one when no longer needed.
- **Data**:
  - `data/chroma` was built from the 20-item mock fixture.
  - `state/state.db` holds test conversations with fake PSIDs. Delete it before real use.
- **Repo**: `.venv/` and `models/bge-m3/` are in the repo folder (both gitignored).
