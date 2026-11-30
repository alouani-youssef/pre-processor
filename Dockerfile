# ── build stage ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

# Install uv (pinned)
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /uvx /bin/

# Copy dependency manifests first (layer-cache friendly)
COPY pyproject.toml uv.lock ./

# Install dependencies only (src/ is not copied yet, so skip installing the project itself)
RUN uv sync --frozen --no-dev --no-install-project

# ── runtime stage ───────────────────────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app

# Copy venv + project source from builder
COPY --from=builder /app/.venv /app/.venv
COPY src/ ./src/
COPY pyproject.toml ./

# Make the venv the default Python
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE ${PORT:-3000}

CMD ["uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "3000"]
