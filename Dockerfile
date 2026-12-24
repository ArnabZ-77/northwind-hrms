# One image: the React app is built, then served by FastAPI. One URL, no CORS.

# --- 1. Build the frontend ---------------------------------------------------
FROM node:24-alpine AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# vite.config.ts writes the build to ../backend/static
RUN npm run build

# --- 2. Python app ------------------------------------------------------------
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/app/backend/.venv/bin:$PATH
COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /usr/local/bin/uv

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
COPY seed/ /app/seed/
COPY --from=web /src/backend/static /app/backend/static

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8000
# Runs migrations, loads seed data if the tables are empty, then starts the server.
CMD ["python", "-m", "app.start"]
