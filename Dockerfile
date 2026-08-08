FROM python:3.11.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN addgroup --system app && adduser --system --ingroup app app
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY migrations ./migrations
COPY configs ./configs
RUN python -m pip install --upgrade "pip==25.1.1" \
    && python -m pip install --force-reinstall .

RUN mkdir -p /app/data && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["cloud-diag-api"]
