# ---- frontend stage (owned by the frontend workstream) ----------------------------------------
# Builds the React app into /fe/dist. node:22 images exist for amd64 and arm64; the lockfile
# lists the linux arm64 and x64 native packages (esbuild, rollup, tailwind oxide, lightningcss).
FROM node:22-bookworm-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build
# ---- end frontend stage --------------------------------------------------------------------------

FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KT_MODEL_DIR=/app/models \
    KT_EMBED_OFFLINE=1 \
    HF_HUB_OFFLINE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download the embedding model chosen by the retrieval eval. Its name lives in the committed
# data/packs/meta.json (data/index/ is git-ignored and absent from a fresh clone), so the
# container needs no key and no network at run time. fastembed and onnxruntime publish
# aarch64 and x86_64 wheels, so this works on both.
COPY app/__init__.py app/config.py ./app/
COPY app/book/__init__.py app/book/embed.py ./app/book/
COPY data/packs/meta.json ./data/packs/meta.json
RUN HF_HUB_OFFLINE=0 KT_EMBED_OFFLINE=0 python -c "import json; from app.book import embed; \
m = json.load(open('data/packs/meta.json'))['embedding_model']; \
embed.embed_query(m, 'warm up'); print('cached', m)"

COPY app ./app
COPY static ./static
COPY data ./data
# React build from the frontend stage, served at / by app/main.py (SPA fallback).
COPY --from=frontend /fe/dist ./frontend/dist

# Packs-only retrieval (no book index in the image): embed the packs' key ideas once at build
# time so the first search after start is instant. Skipped quietly when there are no packs.
RUN python -c "from app.book.index import PackIndex; p = PackIndex(); print('pack docs', len(p.docs))"

# Run as an unprivileged user. Only these folders are writable at run time (compose mounts named
# volumes on them; an empty named volume inherits this ownership). Everything else is read-only.
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin kalvi \
 && mkdir -p /app/logs /app/data/state /app/data/cache /app/data/index /app/data/book \
 && chown -R kalvi:kalvi /app/logs /app/data/state /app/data/cache /app/data/index /app/data/book
USER 10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

# --no-server-header: do not announce the server software on every response.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
