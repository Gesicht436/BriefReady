# syntax=docker/dockerfile:1.7

# Stage 1: Build Vite + React frontend
FROM node:26-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci
COPY frontend/ ./
ARG VITE_TURNSTILE_SITE_KEY=1x00000000000000000000AA
ENV VITE_TURNSTILE_SITE_KEY=${VITE_TURNSTILE_SITE_KEY}
RUN npm run build

# Stage 2: Python 3.14 FastAPI serving API + built frontend/dist
FROM python:3.14-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PORT=8000 \
    FRONTEND_DIST_DIR=/app/frontend/dist

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /bin/uv
WORKDIR /app

COPY pyproject.toml uv.lock* ./
COPY backend/ ./backend/
RUN uv sync --no-dev --frozen || uv sync --no-dev

COPY alembic.ini ./
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

RUN useradd --create-home --shell /bin/false appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn briefready.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
