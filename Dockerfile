# ── build stage ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

# Install uv
RUN pip install --no-cache-dir uv

# Copy dependency manifests first (layer-cache friendly)
COPY pyproject.toml uv.lock ./

# Install dependencies into a virtual-env inside the image
RUN uv sync --frozen --no-dev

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
