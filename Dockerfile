FROM python:3.11.13-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

RUN addgroup --system app && adduser --system --ingroup app app
WORKDIR /app

COPY --chown=app:app pyproject.toml uv.lock README.md alembic.ini ./
COPY --chown=app:app src ./src
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app configs ./configs
COPY --chown=app:app packages ./packages
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app corpus ./corpus
COPY --chown=app:app extensions ./extensions
RUN uv sync --frozen --no-dev --no-editable

USER app
EXPOSE 8000
CMD ["cloud-diag-api"]
