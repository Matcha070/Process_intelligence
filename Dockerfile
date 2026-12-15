# One image: built React app + FastAPI (served by api.server at / and /api).
# docker compose up  ->  http://localhost:8000   (see docs/Deploy.md)

# --- frontend build ---------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- backend ----------------------------------------------------------------
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Dependencies first so code changes do not reinstall them.
COPY pyproject.toml README.md ./
RUN pip install .

COPY alembic.ini ./
COPY backend/ backend/
COPY scripts/ scripts/
COPY datasets/ datasets/
COPY docker/entrypoint.sh /usr/local/bin/upi-entrypoint
COPY --from=web /web/dist /app/static

RUN useradd --create-home --uid 10001 upi \
    && mkdir -p /data && chown upi /data \
    && chmod +x /usr/local/bin/upi-entrypoint
USER upi

ENV UPI_STATIC_DIR=/app/static \
    UPI_SECRET_KEY_FILE=/data/secret.key \
    UPI_AUTH_MODE=dev \
    PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz')"
ENTRYPOINT ["upi-entrypoint"]
CMD ["sh", "-c", "cd /app/backend && exec uvicorn api.server:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
