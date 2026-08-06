# syntax=docker/dockerfile:1
#
# One image serves both the API and the worker (docker-compose.yml picks the
# command per service) — same dependency set, same code, no reason to build
# it twice. Uses the `oracle` OCR provider's dependency footprint (core deps
# only, no torch/easyocr): rebuild with `uv sync --extra ocr` or
# `--extra rapidocr` added below if a real-OCR image is needed.

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.32@sha256:0d127b3a7049b879a6e18a79c7f33fea59aa83c226464248f89cfb716a6b96f5 /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependencies first, so an app-code-only change doesn't invalidate this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY . .
RUN uv sync --frozen --no-dev

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS runtime

RUN groupadd --system app && useradd --system --gid app --home-dir /app --create-home app

WORKDIR /app
COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:${PATH}" \
    DOCSIGHT_ENV=production \
    DOCSIGHT_STORAGE_ROOT=/data/storage \
    DOCSIGHT_DATABASE_URL=sqlite+pysqlite:////data/docsight.sqlite3

# Shared with the worker container via a named volume (docker-compose.yml) so
# both processes see the same SQLite file and rendered page images.
RUN mkdir -p /data/storage && chown -R app:app /data

USER app
EXPOSE 8000

CMD ["uvicorn", "docsight.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
