# Multi-stage build: wheels are compiled once, then copied into a slim runtime.
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY app ./app
RUN pip install --prefix=/install .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# libpq for psycopg, curl for the container healthcheck, tini for signal handling.
# tesseract-ocr is the OCR engine for scanned pages, and the Arabic pack is
# installed because the platform is Arabic-capable: an English-only OCR in an
# Arabic-first product is a gap, not a detail. Without the engine a scanned
# document fails with `ocr_unavailable` rather than indexing empty text.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libpq5 curl tini tesseract-ocr tesseract-ocr-ara \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 aegis

COPY --from=builder /install /usr/local
WORKDIR /app
COPY --chown=aegis:aegis app ./app
COPY --chown=aegis:aegis alembic ./alembic
COPY --chown=aegis:aegis alembic.ini pyproject.toml ./

USER aegis
EXPOSE 8000

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
