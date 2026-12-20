# V-Cute summary

## P1 (home WSL, OpenRouter, real catalog): 2026-12-20

Branch `p1` (from `p0.6`), one commit per task, reports in `docs/reports/P1-*.md`. Tests: **680 passed, 2 skipped**.

Phase F showed that the P0.6 bot:
- answered with ~3 products every turn and repeated its greeting;
- forgot what the customer had said;
- invented shop facts and colours;
- said "em đã báo nhân viên" when nobody had been told.

P1 rebuilds the turn as a pipeline. Code decides; the model only writes the connecting prose.

| Task | What changed | Report |
| --- | --- | --- |
| P1-0 | Identity "Vali giá tốt"; `shop_info.md` is the source of truth (service guard); catalog clean-up (176 fixes); no internal ids | P1-0.md |
| P1-1 | Per-customer conversation state: slots, topic, products shown, focus; referents ("cái đó", "con 620", "mẫu thứ 2") | P1-1.md |
| P1-2 | Intents + slots: rules, plus a strict-JSON router model when unsure. Intent accuracy 98% synthetic / 100% real (auto mode) | P1-2.md |
| P1-3 | Deterministic dialogue policy: fixed texts, one clarifying question, 1 main pick (+1), no re-greeting, varied closing, budget sanity | P1-3.md |
| P1-4 | Curated knowledge (`config/knowledge/*.md`, **cần chủ shop duyệt**) loaded by topic | P1-4.md |
| P1-5 | Structured answers: the model returns JSON picks by label; product lines (size, price when listed, kg, features, warranty, link) are rendered from data; the guard checks only the model's words | P1-5.md |
| P1-6 | Truthful hand-off: pluggable notifier (Telegram optional), wording by delivery and staff hours, auto-resume note, order/wholesale/price alerts | P1-6.md |
| P1-7 | Price / colour / stock sheet (CSV, optional XLSX) merged at ingest with a report; template in `data/input/` | P1-7.md |
| P1-8 | Conversation eval: 18 scripted scenarios + Phase F replay (local only), rule checks, LLM judge with cost; 11 fixes found by it; model comparison | P1-8.md |
| P1-9 | CLAUDE.md architecture, DEPLOY.md (Telegram, shop content, price sheet, VPS 2 vCPU / 4 GB), `./config` mounted read-only | P1-9.md |

### Where the bot stands (P1-8)
- **Scripted conversations:**
  - rule checks pass 35/36 (97%);
  - judge, 0–2: answered 1.66, products 1.60, asking 1.69, tone 1.26.
- **Phase F replay:**
  - rule checks pass 56/57 (98%);
  - judge: answered 1.36, products 1.29, asking 1.32, tone 1.04;
  - these are long conversations where testers probed the bot.
- **Single-turn sets:** fixture 81%, real 81%. This is lower than 96% at P0.6 because P1 changed old expectations on purpose: shop info now answers warranty, hours and hotline, and each turn shows one main pick instead of a list.
- **Latency:** p50 ≈ 2–2.5 s per reply.
- **Cost:** ≈ $0.65 per 1,000 messages with qwen3-14b, ≈ $0.49 with deepseek-v4-flash.
- **Judge cost:** ≈ $0.39 per run; about $1.55 spent in total.

### Open points / needs the owner
1. **Review `config/knowledge/*.md`.** See the list in P1-4.md. These files are written as general advice and need the owner's wording.
2. **Telegram is not configured.** The secrets file has no token, so the null notifier is active and the bot never says "đã báo". Set `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` to enable alerts (DEPLOY.md §6).
3. **No prices, stock or colours on the site.** Fill `data/input/price_sheet_template.csv`, dry run, re-ingest (DEPLOY.md §5b).
4. **Answer model:** P1-8 recommends trying `deepseek/deepseek-v4-flash` (`OPENROUTER_MODEL`). It is better on the scripted judge scores and ~25% cheaper, based on one run each.
5. **Phase F weak spots:**
   - near-identical answers to repeated questions;
   - colour questions the data cannot answer;
   - "other brands" questions.
6. **Rotate the secrets used during Phase F:** OpenRouter key, Page token, app secret, ngrok authtoken.

### How to run (P1)
```
. .venv/bin/activate
pytest -q
python -m pipelines.ingest --data data/input/hungphat_products_20261219.json --chroma data/chroma [--price-sheet ...]
python -m scripts.eval_conversations --judge [--answer-model deepseek/deepseek-v4-flash] [--phase-f state/conversations-*.md]
python -m scripts.eval_questions --score --catalog real
docker compose up -d   # config/ is mounted: edit shop_info.md / knowledge, then docker compose restart app
```

# P0 + P0.5 + P0.6 summary

## P0.6 (home WSL, OpenRouter, real catalog): 2026-12-19

Branch `p0.6` in `~/V-cute` (home WSL), 11 commits on top of `refactor/p0` (`d90c379`), **not pushed** (no GitHub
credentials on this PC) → exported with `scripts/export_release.sh`. Plan: `docs/PLAN-P0.6.md`, appended to
`docs/PLAN.md`. Each task has its report in `docs/reports/`.

`python -m pytest -q`: **450 passed, 1 skipped**; `RUN_MODEL_TESTS=1` (real bge-m3): 4 passed.

| Task | Status | Commit | Evidence |
|---|---|---|---|
| docs | done | `ab0d8d2` | P0.6 plan in `docs/` and appended to `PLAN.md` |
| H-1 Home setup | done | `87f9104` (+ update in `195036e`) | repo from bundle, venv (uv, CPU torch 2.14.1), `.env` (secrets not printed to files, not committed), CLAUDE.md environment; bge-m3 complete (weights file downloaded by the user, SHA256 checked) |
| H-2 OpenRouter provider | done | `94cbe2f` | `llm.active: openrouter`, `qwen/qwen3-14b`, reasoning off; smoke 3.2 s; upstream logged |
| H-3 Real data | done | `a57e017` | sitemap crawl of hungphat-jsc.com: 93 lines / 190 variants, **no prices on the site** → "Giá: liên hệ" handling |
| P0.6-1 Form of address | done | `723eefc` | anh/chị by default, stored self-identification, deterministic fix of a guessed "anh"/"chị" |
| P0.6-2 No impossible promises | done | `4697f1e` | prompt rules + promise guard (photo, discount, order, call, stock, shipping) + hand-over template |
| P0.6-3 Comparisons & trip length | done | `7b08169` | comparison facts computed in code, comparison guard, trip-length size hint |
| P0.6-4 Tone & length | done | `1597d96` | softer tone, no template leaks, 130-word limit with trim |
| P0.6-5 Shop info | **input missing** | `db886ad` | `SHOP_INFO` not given: optional `config/shop_info.md` loader, inactive |
| P0.6-6 Eval | done (REAL_QUESTIONS not given) | `195036e` | fixture **51/53 (96 %)**, real catalog **32/32 (100 %)**; fixes for invented warranty/address, missing hand-over, prices, links |
| P0.6-7 Docker + hand-off | done | `2878b12` | CPU image **2.34 GB** (CUDA: 6.46 GB); ingest 190/190 in Docker, `/ready` 200, 5-turn demo OK; DEPLOY.md |

### Where the bot stands (`P0.6-eval.md`)

| | GLM, P0.5 | OpenRouter qwen3-14b, P0.6 |
|---|---|---|
| Score | 39/42 (93 %), fixture | fixture 51/53 (96 %), real catalog 32/32 (100 %) |
| Latency p50 / p95 | 9.8 s / 15.5 s | 5.4 s / 11.3 s (fixture), 5.8 s / 10.4 s (real) |
| LLM p50 / p95 | 8.5 s / 14.3 s | 4.8 s / 10.3 s, 5.2 s / 9.8 s |

### Open points

- **Rotate the OpenRouter key**: during H-1 it was shown once in the agent's terminal output (not written to any
  file but `.env`, not in git).
- `SHOP_INFO` (address, hotline, shipping, returns) and `REAL_QUESTIONS` were not given. Without shop info the bot
  says it has no such information and offers "gặp nhân viên"; the guard blocks invented addresses/phones/warranty.
- The real site lists no prices: every price question goes to staff. Suitcase pages list no colours.
- Docker Desktop on this PC: registry pulls and BuildKit hang, container DNS fails; workarounds in DEPLOY.md
  (troubleshooting) and P0.6-7.md.
- Demo quality notes for P1: colour question on suitcases, a follow-up after `#bot on` lost the product line,
  slow first answer after container start (cold embedding).
- Facebook is not set up (out of scope here); Messenger was mocked everywhere.

## How to run (P0.6, home WSL)

```sh
. .venv/bin/activate
python -m pytest -q
python -m scripts.llm_smoke                                         # OpenRouter (OPENROUTER_API_KEY in .env)
CHROMA_PATH=data/chroma_fixture DATA_PATH=tests/fixtures/sample_products.json python -m pipelines.ingest
DATA_PATH=data/input/hungphat_products_20261219.json python -m pipelines.ingest      # real catalog -> data/chroma
python -m scripts.eval_questions --score --catalog fixture          # -> docs/reports/P0.6-eval-fixture.md
python -m scripts.eval_questions --score --catalog real             # -> docs/reports/P0.6-eval-real.md
TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu docker compose build app   # see DEPLOY.md on Docker Desktop
```

The sections below are the P0 / P0.5 summary from the company dev server (paths and commands of that time).

# P0 + P0.5 summary (company dev server)

Branch `refactor/p0` in `/home/vht/phamchivy/V-cute`: 16 commits on top of `main` (`dc954a8`), **not pushed**.
Each task has its own report in `docs/reports/`. The plans are in `docs/PLAN.md` (P0 and P0.5) and
`docs/IMPLEMENTATION_PLAN.md` (P0). The repo `CLAUDE.md` is a copy of `WP/Claude_V-cute.md`.

`python -m pytest -q`: **279 passed, 1 skipped** (the skipped one is the real-model test, `RUN_MODEL_TESTS=1`).

## P0.5: correct answers, consistent persona, measurable eval

| Task | Status | Commit | Evidence |
|---|---|---|---|
| docs | done | `ad61da9` | P0.5 plan appended to `docs/PLAN.md` |
| P0.5-1 Constraint parsing & filtered retrieval | done | `31c6175` | q04 / q29 / q06 now list exactly the right products (UZO 20" 790k + Pika 18" 590k; 2103 hồng pastel + UZO hồng đào; only TSA models) |
| P0.5-2 V-Cute persona & answer guard | done | `414ce61` | new system prompt; `persona.tidy()`; guard on prices, sizes and English words, with one rewrite and then a template |
| P0.5-3 Scored eval | done | `a086ba7` | 42 questions with machine checks; `eval_questions --score`; **39/42 PASS (93 %)** |
| P0.5-4 Latency visibility | done | `9c51845` | stage timings, tokens, served model and retries in every log line; p50/p95 per stage in the eval report |
| P0.5-5 Packaging & hand-off | done | `01f87e2` | torch in `requirements-torch.txt`, `TORCH_INDEX_URL`; CUDA image `vcute-app:p0.5` built and smoke-tested; `scripts/export_release.sh`; dev server cleaned |
| P0.5-6 Real data | **skipped** | – | WP has no crawled product data (time-series CSVs, model zips, crawler code only). Reason written in `PLAN.md`. |

### Where the bot stands (full eval, real GLM, `P0.5-eval.md`)

| | |
|---|---|
| Score | **39/42 PASS (93 %)**: 0 content fails, 0 LLM errors, 3 answers 3–8 words over the 120-word limit |
| Persona | no teencode or "khách iu", max 1 emoji, ≤ 3 products, ≤ 1 link, "bạn" only when the customer uses it |
| Answer guard | 47/47 first answers passed (the rewrite path fired once in the P0.5-3 run) |
| Latency per answer | p50 **9.8 s**, p95 **15.5 s**. LLM 8.5 s / 14.3 s, query embedding 1.2 s, retrieval < 2 ms |
| Tokens | prompt p50 1.9k (2.9k with long lists), completion ~150 |
| Model actually served | `zai/zai-org/glm-5.3-cc-hf-fp8-encrypt` behind the `glm-4.7-cc` alias |

Before P0.5, the same questions missed existing products under price or colour limits, claimed "tất cả" / "không có" on partial lists, and wrote teencode ("khách iu", "nì", "hem", "hihi").

## P0 task status

| Task | Status | Commit | Evidence |
|---|---|---|---|
| docs | done | `cb75844`, `05ea04b`, `a25fe37` | `CLAUDE.md`, `docs/PLAN.md`, `docs/IMPLEMENTATION_PLAN.md` |
| P0-1 Skeleton & cleanup | done | `d63df94` | `app/` layout, `pipelines/`, lock file; ingest of 20 fixture products with real bge-m3 (40 s, 2.66 GB RSS) |
| P0-2 LLM layer | done | `faf2503` | GLM (OpenAI-compatible, thinking off) + Ollama; smoke call returns Vietnamese text in 2.6 s |
| P0-3 Webhook & state | done | `f9b046a` | HMAC, dedup, per-sender FIFO, SQLite WAL, Send API retry/split; all payload fixtures tested |
| P0-4 Conversation & handoff | done | `b163085` | commands, pause/resume, admin echo, history; e2e tests + manual run with real model |
| P0-5 Packaging & ops | done | `b2f3be3` | image built with Harbor/Nexus, ingest in container, `/ready` 200, signed POST 200 / bad 403, graceful drain |
| P0-6 E2E & deploy notes | done | `e8e52ce` | 5-turn demo `OK` against the container; 30-question eval reviewed; `docs/DEPLOY.md` |

## How it works

1. Meta sends `POST /webhook`. The app checks the `X-Hub-Signature-256` HMAC (wrong: 403), drops duplicate `mid`s (SQLite), queues the event in the customer's own FIFO queue and acks 200 at once.
2. A worker thread then runs the orchestrator:
   - commands ("gặp nhân viên", "dừng bot", "bật bot", admin `#bot on`); paused or disabled: stay silent
   - **parse constraints** (category, material, size, colour, features, price, "rẻ nhất / nhẹ nhất"), merged with up to 2 earlier customer turns
   - **filtered retrieval** over the whole catalog (bge-m3 ranking inside the filters). If nothing matches, filters are relaxed in a fixed order, and the prompt says so ("shop KHÔNG có ... đúng yêu cầu"). When the list is complete, the prompt says that too, so only then may the bot say "tất cả" or "không có".
   - prompt with the last 5 turns and the form of address (anh/chị or bạn) → GLM (an error gives a polite fallback)
   - Markdown clean-up and `tidy()` (teencode, pet names, emoji cap)
   - **answer guard**: every price and size must come from the context or the customer, and there must be no English words; otherwise one rewrite, then a template built from the context
   - Send API; the turn and the stage timings are logged and saved
3. Any Page Inbox reply (an echo without our `vcute_bot` metadata) pauses the bot for that customer for `HANDOFF_PAUSE_MINUTES`.

## How to run

All commands run from the repo root.

### Dev environment (venv)

```sh
python3 -m venv .venv && . .venv/bin/activate      # Python 3.10
pip install -r requirements-torch.txt -r requirements.lock.txt -r requirements-dev.txt   # Nexus mirror
cp .env.example .env && chmod 600 .env              # FB_*, GLM_BASE_URL (with /v1), GLM_API_KEY, ...
mkdir -p models   # put the bge-m3 files in models/bge-m3/
python -m pytest -q                                 # fakes only, ~30 s
python -m scripts.llm_smoke                         # one real GLM call + ping
```

### Ingest (build the index): required again after P0.5

```sh
python -m pipelines.ingest                          # DATA_PATH (default: tests/fixtures/sample_products.json) -> data/chroma
DATA_PATH=/path/all_products_x.json python -m pipelines.ingest   # real data: Product JSON, crawler JSON or CSV
```

The index now carries filter metadata and `schema_version` 2. An index built by P0 is refused (`/ready` 503, `index:false`) until ingest is re-run. Restart the app after every ingest.

### Gunicorn on the host / Docker compose

```sh
gunicorn -c gunicorn.conf.py "app.main:create_app()"          # 0.0.0.0:8000, 1 worker x 8 threads
docker compose build app                                      # CUDA torch (default)
TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu docker compose build app   # CPU-only (needs that index reachable)
docker compose --profile tools run --rm ingest
docker compose up -d app
APP_TAG=<previous> docker compose up -d app                   # rollback
```

On the dev server `vht` needs `sudo` for docker.

### Eval, simulator, release

```sh
python -m scripts.eval_questions --score              # 42 questions, real GLM, ~15 min -> docs/reports/P0.5-eval.md, exit 1 < 90 %
python -m scripts.eval_questions --only q04,q29       # transcript of a subset
python -m scripts.simulate_chat --app-url http://127.0.0.1:8000 --script scripts/demo_chat.txt   # app must use the mock sink
scripts/export_release.sh [OUT_DIR]                   # archive + git bundle + SHA256SUMS (default ../vcute-release)
```

Details for operators are in `docs/DEPLOY.md`: logs (section 7), CUDA vs CPU image (3), release export (8).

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
6. **Real product data** (P0.5-6, not done yet):
   - Run the crawler, or export the data to the `Product` JSON.
   - Set `INGEST_INPUT_DIR` / `INGEST_INPUT_FILE`, run `ingest`, then `docker compose restart app`.
   - Check the parser and filters on the real vocabulary (category names, colours such as "ghi", sizes in cm).
   - **Rewrite the eval expectations for the real catalog and re-run `--score`**: the 42 questions name fixture products.
7. **`.env` on the target host**:
   - real FB values, `GLM_API_KEY`, a random `LOG_HASH_SALT`
   - **no mock `FB_GRAPH_API_URL`**
   - `APP_UID`/`APP_GID` owning `./data` and `./state`
   - a unique `APP_TAG` per release (git sha)
8. Host resources:
   - ~7 GB disk per CUDA image (less with the CPU build);
   - ~3 GB RAM for the app (+ ~3 GB during ingest);
   - network access to the LLM gateway, `graph.facebook.com` and Cloudflare.
9. Tell the staff how the handoff works:
   - Their reply pauses the bot for that customer for `HANDOFF_PAUSE_MINUTES` (default 60).
   - `#bot on` hands back; the customer sees that message.
10. Optional: a Get Started button (payload `GET_STARTED`) via the Messenger Profile API.

## Decisions I took without asking

Details are in each report.

**P0**
- **No `openai` package**: the GLM client is a small `requests` client. GLM thinking is off: it only added latency, and the answer was sometimes empty.
- **Retrieval**: our own bge-m3 embeddings, Chroma cosine, one document per product; `top_k` 6; a follow-up query also uses the previous user message.
- **Formatter**: deterministic Markdown clean-up only.
- **Handoff**:
  - "gặp nhân viên" pauses the bot (same timer as an admin reply);
  - messages received during a pause are stored but not answered;
  - staff turns reach the LLM labelled as staff messages.
- **Runtime**: 1 gunicorn worker × 8 threads, event queue drained on SIGTERM; model and index are volumes; non-root image.

**P0.5**
- **Filtering in Python over the whole catalog**, not Chroma `where` filters:
  - colour matching is hierarchical ("hồng" covers "hồng pastel");
  - relaxation needs several passes;
  - sizes of one model are grouped into one entry, and `top_k` counts these entries.
- **"tầm X" / a bare budget allow 10 % over**; "dưới X" is strict. Ambiguous messages (two sizes, vải + nhựa) get no hard filter.
- **Persona**:
  - anh/chị by default, "bạn" only when the customer calls the shop "bạn" (not "bạn gái", "bạn mình");
  - fixed texts (welcome, handoff, fallback) rewritten in the same voice;
  - `tidy()` cleans what the prompt alone did not stop.
- **Guard leniency**:
  - prices the customer wrote (budgets), and differences of two context prices ("rẻ hơn 200k"), are allowed;
  - the general-advice sizes 18/20/24/28 are allowed;
  - words that appear in the context (brands, "mint", "navy") are not counted as English.
- **`max_tokens` 1500 → 450**: measured answers take ~150 tokens (p95 ~200), so 450 leaves room without allowing essays.
- **Eval scoring**:
  - a persona miss fails the item;
  - "ends with a question" is reported only;
  - an item answered with the fallback because of a gateway error is re-asked once and counted as an LLM error, not as a content fail.
- **Docker**: torch gets its own layer; `TORCH_TRUSTED_HOST` added for an http mirror of the CPU index.
- **Release export** defaults to `../vcute-release` (= `WP/vcute-release` when the repo sits in WP). The copy in `WP/vcute-release` was made on the server and downloaded.
- **"cái nào nhẹ hơn" sorts by weight** only with "nào", so "vải hay nhựa nhẹ hơn?" stays a general question.

## Main risks / next steps (P1)

- **Real data (P0.5-6)**:
  - The parser rules and the eval are tuned on the 20-product fixture.
  - Real category or colour names, and sizes in cm, need checking.
  - The 42 eval expectations must be rewritten for the real catalog.
- **Answer length**:
  - 2–3 of 47 answers per run are 3–8 words over 120.
  - Options: a word-count check in the guard (one more LLM call, ~8 s, for ~5 % of answers), or a limit of 130.
- **Claims are not checked**: the guard checks numbers and words only.
  - Seen: "vải thường nhẹ hơn nhựa" (not true for UZO 20"); a 20" suitcase suggested for a long trip.
  - The eval's `must_not_claim` catches only the claims it lists.
- **Latency is the gateway**:
  - 8.5 s p50 / 14 s p95 for ~150 output tokens; 30–50 s outliers.
  - One run had a 10 s outage (connection refused) that sent 5 fallbacks.
  - Query embedding on CPU adds 1.2 s (a GPU, a smaller/ONNX model, or a query cache).
- **The served model can change** behind the `glm-4.7-cc` alias. The `model` log field now shows it.
- **CPU image**:
  - The default image carries ~4 GB of unused CUDA packages (no GPU in compose).
  - Building the CPU image needs a PyPI proxy of `download.pytorch.org/whl/cpu`, which the company Nexus lacks.
- **Durability** (from P0): events still queued at a hard kill are lost; `processed_mids` is never pruned.
- **Pausing**: any echo without our metadata pauses the bot, including Page automations (deploy step 4).

## State left on the dev server (`vht-virtual-machine`)

- **No vcute container running** (`docker compose down` done). The other projects' containers, including the service on port 8000, were not touched.
- **Images**:
  - `vcute-app:p0.5` (this release, CUDA, smoke-tested: `/ready` 200, one simulated chat);
  - `vcute-app:p0-6` (previous, for rollback);
  - `p0-5` deleted.
- **`.env` still has `APP_TAG=p0-6`**: set `APP_TAG=p0.5` before the next `docker compose up -d`. p0-6 predates the schema-v2 index.
- **Data**:
  - `data/chroma` is the schema-v2 index of the 20-product fixture;
  - `state/` is empty (`state.db` deleted).
- **Repo**: `.venv/` and `models/bge-m3/` sit in the repo folder (both gitignored). Temporary files under `/tmp` were removed.
- **Disk**: 91 % used (17 GB free).

## Hand-off copies on this PC

- `WP/vcute-reports/`: `IMPLEMENTATION_PLAN.md` and `reports/` (all P0 and P0.5 reports, this summary, `P0.5-eval.md`).
- `WP/vcute-release/`:
  - `vcute-refactor-p0-<sha>.tar.gz` (source) and `vcute-refactor-p0.bundle` (history);
  - `RELEASE.txt`, `SHA256SUMS`.
