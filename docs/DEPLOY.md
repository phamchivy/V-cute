# V-cute — deploy guide (P0/P1, one Page, 1-week live test)

Audience: whoever runs the bot on a Linux host with Docker. Everything runs from the repo root.

## 1. What runs

| Service (compose) | Profile | Purpose |
|---|---|---|
| `app` | default | gunicorn (1 worker, 8 threads) serving `/webhook`, `/health`, `/ready` on port 8000 |
| `ingest` | `tools` | one-off job: products → bge-m3 → Chroma index in `./data/chroma` |
| `tunnel` | `deploy` | cloudflared: public HTTPS hostname → `http://app:8000` |
| `ollama` | `local` | optional local LLM (`LLM_ACTIVE=local`) |

The image holds code only. Volumes (bind mounts):

| Host path | In container | Mode | Content |
|---|---|---|---|
| `./models/bge-m3` | `/app/models/bge-m3` | read-only | BAAI/bge-m3 files (`config.json`, `pytorch_model.bin`, tokenizer, ...) ~2.3 GB |
| `./data` | `/app/data` | read-write | Chroma index (`data/chroma`) |
| `./state` | `/app/state` | read-write | `state.db` (SQLite WAL: history, bot on/off, pauses, processed mids, conversation state) |
| `./config` | `/app/config` | read-only | `shop_info.md`, `knowledge/*.md`, prompts, `models.yaml` (P1: edit on the host, then `docker compose restart app`) |
| `$INGEST_INPUT_DIR` | `/app/input` | read-only, ingest only | product file (`$INGEST_INPUT_FILE`) |

**VPS minimum: 2 vCPU / 4 GB RAM** (bge-m3 on CPU ≈ 2.6 GB resident; one query embedding ≈ 0.1–0.3 s on 2 vCPU;
the LLM runs remotely). 8 GB RAM is comfortable if ingest runs on the same host while the app is up.

Host needs: Docker + compose v2, disk for the image (CPU build ≈ 2.3 GB, CUDA build ≈ 6.5 GB), ~4 GB RAM for the
app (bge-m3 ≈ 2.6 GB), outbound HTTPS to the LLM API (OpenRouter by default), `graph.facebook.com` and Cloudflare.
**A host without a GPU should build the CPU image** (`TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu`, see
"CUDA or CPU image"): bge-m3 runs on the CPU either way, the CUDA libraries are dead weight.

## 2. Environment variables (`.env`, start from `.env.example`)

| Variable | Required | Meaning |
|---|---|---|
| `FB_PAGE_ACCESS_TOKEN` | yes | Page access token (Meta app → Messenger → Access tokens) |
| `FB_APP_SECRET` | yes | App secret; every webhook POST is checked against it (403 otherwise) |
| `FB_VERIFY_TOKEN` | yes | any random string; the same value goes into the Meta webhook form |
| `FB_APP_ID` | recommended | our app id; second signal to recognise the bot's own echoes |
| `FB_GRAPH_API_URL`, `FB_GRAPH_API_VERSION` | no | default `https://graph.facebook.com`, `v19.0` |
| `OPENROUTER_API_KEY` | yes (openrouter) | OpenRouter key (openrouter.ai → Keys). Default provider since P0.6 |
| `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL` | no | override `https://openrouter.ai/api/v1` and `qwen/qwen3-14b` from `config/models.yaml` |
| `GLM_BASE_URL` | yes (glm) | OpenAI-compatible base **including `/v1`** |
| `GLM_API_KEY` | yes (glm) | gateway key |
| `GLM_MODEL` | no | overrides `llm.providers.glm.model` in `config/models.yaml` |
| `LLM_ACTIVE` | no | `openrouter`, `glm` or `local`; default `llm.active` in `config/models.yaml` (`openrouter`) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | local only | e.g. `http://ollama:11434` |
| `LLM_ROUTER_MODE` | no | intent router: `auto` (model only when rules are unsure, default), `always`, `off` |
| `LLM_ANSWER_FORMAT` | no | `json` (default: model picks products, code renders their facts) or `text` (legacy prose) |
| `HANDOFF_PAUSE_MINUTES` | no | pause after "gặp nhân viên" or an admin reply (default 60); after it, an unanswered customer gets "nhân viên chưa kịp phản hồi, em hỗ trợ trước nha" and the bot continues |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | no | staff alerts (hand-off, order, wholesale, unlisted price) to a Telegram chat. Without both, nothing is sent and the bot never says "em đã báo nhân viên" |
| `PAGE_INBOX_URL` | no | link to the Page inbox, put in every staff alert |
| `NOTIFY_REPEAT_HOURS` | no | order / wholesale / price alerts at most once per customer and intent in this window (default 6) |
| `SHOP_INFO_PATH`, `KNOWLEDGE_DIR` | no | default `config/shop_info.md`, `config/knowledge` |
| `PRICE_SHEET_PATH` | no (ingest) | shop price / colour / stock sheet merged at ingest, e.g. `/app/data/input/price_sheet.csv` |
| `LOG_LEVEL`, `LOG_HASH_SALT` | no | logs are JSON; sender ids are hashed with the salt — set a random salt |
| `APP_IMAGE`, `APP_TAG` | yes | image name and tag; **use a unique tag per release** (git sha) for rollback |
| `APP_PORT` | no | host port (default 8000) |
| `APP_UID`, `APP_GID` | yes | uid/gid owning `./data` and `./state` on the host (`id -u`, `id -g`) |
| `BASE_IMAGE`, `PIP_INDEX_URL`, `PIP_TRUSTED_HOST` | build | leave empty for Docker Hub / PyPI; company mirrors, e.g. `harbor.vht.vn/proxy-cache/library/python:3.10-slim`, Nexus `.../repository/pypl/simple` |
| `TORCH_INDEX_URL`, `TORCH_TRUSTED_HOST` | build | `https://download.pytorch.org/whl/cpu` = CPU-only image (**use this on hosts without a GPU**); empty = CUDA torch from `PIP_INDEX_URL` (see "CUDA or CPU image") |
| `INGEST_INPUT_DIR`, `INGEST_INPUT_FILE` | ingest | folder + file name of the product data |
| `CLOUDFLARE_TUNNEL_TOKEN` | deploy | token of the Cloudflare tunnel |

Model/retrieval knobs (`top_k`, history turns, LLM timeout/retries, temperature) are in `config/models.yaml`
(baked into the image; change → rebuild). Never put URLs or keys there.

## 3. First deployment

```sh
git checkout <release-tag-or-sha>
cp .env.example .env && chmod 600 .env       # fill in the values above
mkdir -p data state models                   # before the first `up`: must exist and be writable by APP_UID:APP_GID
# copy bge-m3 into ./models/bge-m3 (e.g. unzip bge-m3.zip -d models/)

export APP_TAG=$(git rev-parse --short HEAD)   # or set it in .env
docker compose build app                       # uses BASE_IMAGE / PIP_INDEX_URL / TORCH_INDEX_URL from .env
docker compose --profile tools run --rm ingest # prints {"msg": "ingest done", "indexed": N, ...}
docker compose up -d app
curl -s localhost:8000/health                  # {"status":"ok"}
curl -s localhost:8000/ready                   # 200 {"status":"ready","checks":{...}} after ~30-60 s
```

If port 8000 is taken on the host, set `APP_PORT` (e.g. 8010) and use that port in the curl lines; the tunnel still
talks to `app:8000` inside the compose network.

`/ready` stays 503 until: index opened and non-empty, bge-m3 loaded (~20 s), LLM gateway reachable (cached 60 s),
SQLite usable. The `checks` object says which one is missing.

### CUDA or CPU image

torch is installed from `requirements-torch.txt` before the rest of the lock, so the same lock serves two builds:

| Build | How | torch | Use when |
| --- | --- | --- | --- |
| CUDA (default) | `TORCH_INDEX_URL` empty | `2.14.1` from `PIP_INDEX_URL` with its nvidia-* / cuda-* libraries | the container gets a GPU, or only the company PyPI mirror is reachable |
| CPU (recommended) | `TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu` | `2.14.1+cpu`, no CUDA libraries | no GPU (the default `docker-compose.yml` gives none: bge-m3 runs on CPU either way); needs Internet access to the PyTorch index |

```sh
# CUDA (default): nothing to set
docker compose build app
# CPU: in .env, or on the command line
TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu docker compose build app
# a plain-http mirror of that index also needs TORCH_TRUSTED_HOST=<mirror-host>
docker compose run --rm --no-deps app python -c "import torch; print(torch.__version__, torch.version.cuda)"
```

- Sizes (`docker image ls`): CPU image 2.34 GB (home WSL, P0.6-7; 0.49 GB compressed layers), CUDA image about 6.5 GB (dev server, P0.5).
- The CUDA libraries are unused unless a GPU is passed to the container
  (`deploy.resources.reservations.devices` in compose, plus the NVIDIA container toolkit on the host).
- The company Nexus has no PyPI-format proxy of the CPU index: `raw-pytorch` serves the index page, but its wheel
  links point to `download-r2.pytorch.org`, which is blocked here. A CPU build therefore needs Internet access, or a
  Nexus `pypi (proxy)` repository for `https://download.pytorch.org/whl/cpu` (ask the Nexus admins). It was not
  built on the dev server for that reason.
- Changing the torch version: edit `requirements-torch.txt` (and the dev venv). The lock never contains torch,
  triton, networkx, `nvidia-*` or `cuda-*` (see the regenerate command in `requirements.txt`).

### Product data

Ingest reads `/app/input/$INGEST_INPUT_FILE`: a JSON list in the `Product` format of
`app/data/schema.py` (see `tests/fixtures/sample_products.json`), or the crawler output
(`all_products_*.json` / `products_summary_*.csv` from `python -m pipelines.crawl.run_crawler`).
The default points at the **mock** fixture — replace it with real data before going live.

**After every re-ingest restart the app** (`docker compose restart app`): ingest recreates the collection and the
running app keeps a handle to the old one.

## 4. Public HTTPS (Cloudflare tunnel)

1. Cloudflare Zero Trust → Networks → Tunnels → create a tunnel (type cloudflared) → copy the token into
   `CLOUDFLARE_TUNNEL_TOKEN`.
2. Public hostname of the tunnel, e.g. `vcute.<domain>` → service `http://app:8000`.
3. `docker compose --profile deploy up -d` (starts `app` and `tunnel`; tunnel waits for app health).
4. `curl -s https://vcute.<domain>/health`.

## 5. Facebook / Meta setup

1. Meta app (type Business) with the **Messenger** product; link the Page; generate the Page access token
   → `FB_PAGE_ACCESS_TOKEN`. App settings → Basic: App ID → `FB_APP_ID`, App secret → `FB_APP_SECRET`.
2. Messenger → Webhooks: Callback URL `https://vcute.<domain>/webhook`, Verify token = `FB_VERIFY_TOKEN`
   → "Verify and save" (the app answers the `hub.challenge`).
3. Subscribe the Page to the fields **`messages`, `messaging_postbacks`, `message_echoes`**.
   `message_echoes` is required for the admin handoff.
4. Permissions: `pages_messaging` (and `pages_manage_metadata` for subscribing). In **Development mode only app
   admins/developers/testers** can talk to the bot; real customers need the app in **Live mode** with
   `pages_messaging` approved (App Review). Plan this before the live week.
5. Optional: Get Started button / greeting via the Messenger Profile API with payload `GET_STARTED`
   (the bot answers with a welcome and quick replies).
6. **Turn off Page automations** (Meta Business Suite → Inbox → Automations: instant reply, away message,
   FAQ, other inbox apps). Their messages arrive as echoes without our tag and **pause the bot** for that customer.

## 5b. Shop content the owner maintains (P1)

| What | Where | After a change |
|---|---|---|
| Shop facts: address, hotline, staff hours, shipping times / fees, COD, warranty, returns, wholesale, creator | `config/shop_info.md` (source of truth; a line marked "(chưa có)" makes the bot say it has no information and offer staff) | `docker compose restart app` |
| General advice: materials, sizes, anti-break, TSA, brands, colours, care | `config/knowledge/*.md` (each file starts "Trạng thái: cần chủ shop duyệt" until reviewed) | `docker compose restart app` |
| Prices, colours, stock, notes per model / size | `data/input/price_sheet.csv` from `data/input/price_sheet_template.csv` (`sku,name,size,price,colors,in_stock,note`) | dry run, then re-ingest + restart (below) |

Price sheet:
```sh
python -m pipelines.price_sheet data/input/price_sheet.csv --data <products.json>   # dry run: updated / unmatched rows
# Docker: PRICE_SHEET_PATH=/app/data/input/price_sheet.csv in .env, then
docker compose run --rm ingest && docker compose restart app
```
Rows that match no product, or several product lines, are listed and skipped. The bot states stock ("còn hàng") only
for products whose sheet row says so; everything else stays "nhân viên kiểm tra giúp".

## 6. Operating the handoff

- Customer types "gặp nhân viên" (or the quick reply) → bot replies once and stays silent for that customer for
  `HANDOFF_PAUSE_MINUTES`. "dừng bot" turns it off for that customer until "bật bot". The reply depends on reality:
  - Telegram alert delivered and staff on shift (hours from `shop_info.md`, Vietnam time) → "em đã báo nhân viên";
  - no Telegram configured, or the alert failed → "nhân viên sẽ đọc tin và trả lời sớm nhất" (never "đã báo");
  - outside staff hours → "nhân viên trực từ 8h sáng ... gọi hotline ...".
- Orders, wholesale and unlisted-price questions also send an alert (once per customer and intent per
  `NOTIFY_REPEAT_HOURS`); the bot keeps answering.
- Pause ran out and no staff reply came → the next customer message gets "nhân viên chưa kịp phản hồi, em hỗ trợ
  trước nha" and the bot answers.
- Telegram setup: create a bot with @BotFather (token), add it to the staff group, send a message there, read the
  group's chat id from `https://api.telegram.org/bot<token>/getUpdates`, put both into `.env`, restart.
- Any staff reply from Page Inbox pauses the bot for that customer for `HANDOFF_PAUSE_MINUTES` (each reply restarts
  the timer). Staff can hand back early by sending `#bot on` (the customer sees that message).
- Customer messages during a pause are stored and visible to the bot later as history.

## 7. Logs and data

- `docker compose logs -f app` — one JSON object per line. Per event: `mid`, `sender` (hashed), `kind`, `outcome`
  (`answered`, `fallback`, `paused`, `command_handoff`, `admin_pause`, ...), `latency_ms`, `llm_provider`,
  `product_ids`. Secrets and message texts are not logged.
- Answered messages also carry where the time went: `embed_ms` (query embedding), `retrieve_ms` (filter + rank),
  `llm_ms` (all LLM calls), `llm_calls` (2 when the answer guard asked for a rewrite), `retries` (extra HTTP attempts),
  `model` (the model id the API returned, e.g. `zai-org/glm-5.3-cc-hf-fp8-encrypt` behind `glm-4.7-cc`),
  `prompt_tokens` / `completion_tokens` (when the API reports usage), plus `filters`, `relaxed`, `guard`,
  `guard_problems` when they apply.
  Slow answers: compare `llm_ms` with `latency_ms`; p50/p95 per stage come from
  `python -m scripts.eval_questions --score` (section "Latency").
- Backup the state DB while running: `sqlite3 state/state.db ".backup state/backup-$(date +%F).db"`.
  Without the `sqlite3` CLI: `docker compose exec app python -c "import sqlite3; sqlite3.connect('/app/state/state.db').backup(sqlite3.connect('/app/state/backup.db'))"`.
- Processed message ids are kept for dedup; history is kept forever in P0 (delete `state.db` to reset everything).

## 8. Update and rollback

```sh
git checkout <new-sha>; export APP_TAG=$(git rev-parse --short HEAD)
docker compose build app && docker compose up -d app       # SIGTERM → gunicorn drains queued events (≤ 25 s)
# rollback: point APP_TAG at the previous tag (image still on the host) and recreate
APP_TAG=<previous-tag> docker compose up -d app
```

- Keep at least the previous image (`docker image ls vcute-app`); do not reuse tags or rely on `latest`.
- If the release changed the index format or embedding model, also re-run `ingest` with the image you roll back to,
  then `docker compose restart app`.
- `state.db` schema is append-only in P0 (tables created if missing), so rollback needs no DB step.
- **Index schema version.** The index stores filter metadata (price, size, category, colours, features) and a
  `schema_version`. A release that raises it (P0.5: version 2) needs `ingest` before the new app becomes ready: the
  app refuses an older index (`/ready` 503 with `index:false`, log `index schema v1 < v2; re-run ...`).

### Release export (hand-off)

```sh
scripts/export_release.sh [OUT_DIR]      # default ../vcute-release; needs a clean tree (commit first)
```

Writes, for the checked-out branch:

| File | Content |
| --- | --- |
| `vcute-<branch>-<sha>.tar.gz` | `git archive` of HEAD: tracked files only (no `.venv`, `models/`, `data/`, `state/`, `.env`; the script refuses if any of them is in git) |
| `vcute-<branch>.bundle` | `git bundle` of the branch, full history: `git clone -b <branch> vcute-<branch>.bundle vcute` |
| `RELEASE.txt` | branch, commit, restore steps, last 30 commits |
| `SHA256SUMS` | `sha256sum -c SHA256SUMS` after copying |

The receiving side still needs `models/bge-m3`, the product data and a filled `.env` (sections 2–3).

## 9. Local check without Facebook

```sh
# terminal 1: app pointed at the mock Send API
FB_GRAPH_API_URL=http://127.0.0.1:8099 gunicorn -c gunicorn.conf.py "app.main:create_app()"
#   (container: set FB_GRAPH_API_URL=http://host.docker.internal:8099 in .env and `docker compose up -d app`;
#    Docker Desktop + WSL: the sink runs in WSL, use the WSL address instead: http://$(hostname -I | cut -d' ' -f1):8099)
# terminal 2
python -m scripts.simulate_chat                          # interactive
python -m scripts.simulate_chat --script scripts/demo_chat.txt
python -m scripts.eval_questions --out /tmp/eval.md      # answers to tests/eval/questions.yaml
```

**Before going live, remove `FB_GRAPH_API_URL` from `.env`** (or set it to `https://graph.facebook.com`) and
recreate the app: with the mock URL the bot answers into the void and customers see nothing.

## 10. Troubleshooting

| Symptom | Check |
|---|---|
| Meta "callback URL could not be validated" | tunnel up? `FB_VERIFY_TOKEN` identical? `curl "https://host/webhook?hub.mode=subscribe&hub.verify_token=...&hub.challenge=1"` must print `1` |
| Webhook POSTs get 403 | wrong `FB_APP_SECRET` (logs: `webhook signature rejected`) |
| `/ready` 503, `index:false` | run ingest; restart app; model dimension mismatch and an old index schema are logged at warm-up |
| `/ready` 503, `llm:false` | OpenRouter: `OPENROUTER_API_KEY` set and valid (`curl -H "Authorization: Bearer $KEY" https://openrouter.ai/api/v1/key` → 200), credits left; GLM: `GLM_BASE_URL` must end with `/v1`, key, gateway reachable from the container. `python -m scripts.llm_smoke` checks the active provider |
| Bot silent for one customer | paused (`outcome: paused` in logs) — staff replied, customer asked for staff, or a Page automation; send `#bot on` |
| Answers are "hệ thống đang bận" | LLM errors/timeouts (`llm failed, sending fallback` in logs) |
| `PermissionError` on `/app/state` | `APP_UID/APP_GID` do not own `./state` / `./data` |
| Docker Desktop (WSL): `docker build` / `compose build` hangs at "load metadata for docker.io/library/python:3.10-slim" | the Desktop credential helper (`"credsStore": "desktop.exe"` in `~/.docker/config.json`) or the Desktop registry proxy hangs. Build with an empty config: `DOCKER_CONFIG=$(mktemp -d) docker compose build app`; if BuildKit still hangs on "resolve", `docker pull` the base image first (or load it) and build with `DOCKER_BUILDKIT=0 docker build ... -t $APP_IMAGE:$APP_TAG .` |
| Docker Desktop (WSL): `/ready` 503 `llm:false`, `Temporary failure in name resolution` inside the container | Desktop's embedded DNS fails on that host. Add to the `app` service (e.g. in a `docker-compose.override.yml`): `dns: [1.1.1.1, 8.8.8.8]`, then `docker compose up -d --force-recreate app` |
| `unable to open database file`, app restarting | `./state` (or `./data`) did not exist: Docker created it as root. `rmdir state && mkdir state`, then `docker compose up -d --force-recreate app` (a plain restart keeps the old bind mount) |
| CPU build fails on torch (no matching version, or download errors from `download-r2.pytorch.org`) | the CPU index is not reachable from this network: build the CUDA default, or point `TORCH_INDEX_URL` at a PyPI-format proxy of `https://download.pytorch.org/whl/cpu` |
