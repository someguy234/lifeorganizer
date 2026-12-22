# syntax=docker/dockerfile:1

FROM node:20-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    LIFEORG_HOST=0.0.0.0 \
    LIFEORG_PORT=8765 \
    LIFEORG_DB_PATH=/data/lifeorganizer.db \
    LIFEORG_CACHE_DIR=/data/cache \
    LIFEORG_BACKUP_DIR=/data/backups \
    LIFEORG_BACKUP_ENABLED=true \
    LIFEORG_FRONTEND_DIST=/app/frontend/dist \
    LIFEORG_INSTAGRAM_COOKIES_FILE=/data/instagram_cookies.txt

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY config ./config
RUN uv sync --frozen --no-dev --extra gdrive

COPY --from=frontend /frontend/dist ./frontend/dist

RUN mkdir -p /data/cache /data/backups
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/api/v1/health || exit 1

CMD ["uv", "run", "lifeorg", "serve", "--host", "0.0.0.0", "--port", "8765"]
