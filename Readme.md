# V-cute

Vietnamese RAG chatbot on Facebook Messenger for Hùng Phát (luggage and bags).
Flask webhook → per-sender queue → commands / handoff → Chroma retrieval (bge-m3) → GLM → Send API.

- Rules and target layout: [CLAUDE.md](CLAUDE.md)
- Task list: [docs/PLAN.md](docs/PLAN.md), implementation notes: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
- Deployment: `docs/DEPLOY.md` (P0-6)

## Quick start (dev)

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env            # fill in GLM_* and FB_* values
# bge-m3 files in ./models/bge-m3 (EMBEDDING_MODEL_PATH)
python -m pipelines.ingest      # builds ./data/chroma from DATA_PATH
pytest -q
```

Crawler (separate deps): `pip install -r pipelines/crawl/requirements.txt`, then
`python -m pipelines.crawl.run_crawler --mode crawl`.
