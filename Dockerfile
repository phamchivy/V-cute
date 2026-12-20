# V-cute app image: code only. models/, data/, state/ are volumes.
#
#   docker build \
#     --build-arg BASE_IMAGE=harbor.vht.vn/proxy-cache/library/python:3.10-slim \
#     --build-arg PIP_INDEX_URL=http://<nexus>/repository/pypl/simple --build-arg PIP_TRUSTED_HOST=<nexus-host> \
#     -t vcute-app:<tag> .
#
# torch comes from requirements-torch.txt, installed first:
#   TORCH_INDEX_URL empty (default)  -> from PIP_INDEX_URL: CUDA build (torch + nvidia-* libraries)
#   TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu -> CPU-only torch, much smaller image
#   (TORCH_TRUSTED_HOST for a plain-http mirror of that index)
#   torch's own dependencies may come from PIP_INDEX_URL too (the CPU index sometimes carries only an sdist of one,
#   e.g. typing_extensions 4.16.0, which cannot build there)
#
# Python minor version must match the dev venv that produced requirements.lock.txt (3.10).
ARG BASE_IMAGE=python:3.10-slim
FROM ${BASE_IMAGE}

ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TRUSTED_HOST=""
ARG TORCH_INDEX_URL=""
ARG TORCH_TRUSTED_HOST=""

ENV PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HOME=/tmp \
    HF_HOME=/tmp/hf \
    XDG_CACHE_HOME=/tmp/cache \
    EMBEDDING_MODEL_PATH=/app/models/bge-m3 \
    CHROMA_PATH=/app/data/chroma \
    STATE_DB_PATH=/app/state/state.db \
    DATA_PATH=/app/data/products.json

WORKDIR /app

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY requirements-torch.txt ./
RUN if [ -n "$TORCH_INDEX_URL" ]; then \
      pip install --index-url "$TORCH_INDEX_URL" ${TORCH_TRUSTED_HOST:+--trusted-host "$TORCH_TRUSTED_HOST"} \
        --extra-index-url "$PIP_INDEX_URL" ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} -r requirements-torch.txt; \
    else \
      pip install --index-url "$PIP_INDEX_URL" ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} -r requirements-torch.txt; \
    fi

COPY requirements.lock.txt ./
RUN pip install --index-url "${PIP_INDEX_URL}" ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} -r requirements.lock.txt \
 && python -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda)"

COPY gunicorn.conf.py ./
COPY config/ config/
COPY app/ app/
COPY pipelines/ pipelines/
COPY scripts/ scripts/
RUN mkdir -p models data state && chown app:app data state

USER app
EXPOSE 8000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

CMD ["gunicorn", "-c", "gunicorn.conf.py", "app.main:create_app()"]
