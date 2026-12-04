# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Frontend build: Vite + TypeScript + Tailwind -> /build/dist
# ---------------------------------------------------------------------------
FROM node:24-slim AS frontend-build

WORKDIR /build

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Backend dependencies installed into a self-contained virtualenv
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS backend-build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install --no-install-recommends --yes build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

COPY requirements.txt ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt

# ---------------------------------------------------------------------------
# Runtime image
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUSTAG_DATA_DIR=/app/data

RUN apt-get update \
    && apt-get install --no-install-recommends --yes curl libgomp1 tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 bustag \
    && useradd --system --uid 10001 --gid bustag --home-dir /app --no-create-home bustag

WORKDIR /app

COPY --from=backend-build /opt/venv /opt/venv
COPY backend ./backend
COPY --from=frontend-build /build/dist ./frontend/dist

RUN mkdir -p /app/data && chown -R bustag:bustag /app

USER bustag

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
