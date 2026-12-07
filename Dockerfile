# syntax=docker/dockerfile:1.7
# ── UI build stage ─────────────────────────────────────────────────────────────
FROM node:22-slim AS ui-builder

WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

# ── build stage ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

# Install uv (pinned)
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /uvx /bin/

# Copy dependency manifests first (layer-cache friendly)
COPY pyproject.toml uv.lock ./

# Install dependencies only (src/ is not copied yet, so skip installing the project itself).
# This includes the spaCy models en_core_web_md / fr_core_news_md, pinned in uv.lock.
RUN uv sync --frozen --no-dev --no-install-project

# Install the project itself so its package metadata exists (server.py reads version("app")).
COPY README.md ./
COPY src/ ./src/
RUN uv sync --frozen --no-dev

# Sentence encoders for document use cases (ENCODERS); each folder records its revision.
RUN uv run --no-sync python -m app.classification.encoder download \
      --to /app/models/encoders/bge-small-en-v1.5 \
 && uv run --no-sync python -m app.classification.encoder download \
      --model-id intfloat/multilingual-e5-small --to /app/models/encoders/multilingual-e5-small

# ── runtime stage ───────────────────────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app

# Copy venv + project source from builder
COPY --from=builder /app/.venv /app/.venv
COPY src/ ./src/
COPY pyproject.toml ./

# Sentence encoders (document use cases), downloaded in the build stage
COPY --from=builder /app/models/encoders ./models/encoders

# Studio UI bundle, served at /ui
COPY --from=ui-builder /ui/dist ./ui/dist

# FastText language identification model, verified against its SHA-256
ADD --checksum=sha256:8f3472cfe8738a7b6099e8e999c3cbfae0dcd15696aac7d7738a8039db603e83 \
    https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz \
    /app/models/lid.176.ftz

# Make the venv the default Python
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTTEXT_MODEL_PATH=/app/models/lid.176.ftz

EXPOSE ${PORT:-3000}

CMD ["uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "3000"]
