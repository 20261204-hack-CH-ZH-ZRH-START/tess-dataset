FROM ubuntu:24.04

COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /uvx /usr/local/bin/

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    SERVICE_NAME=tess-dataset \
    TESS_DATASET_HOST=0.0.0.0 \
    TESS_DATASET_PORT=8085 \
    TESS_DATASET_DATA_DIR=/app/data \
    LOG_LEVEL=INFO

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 tess \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/tess tess

WORKDIR /app

COPY pyproject.toml uv.lock README.md /app/
COPY src /app/src
COPY data /app/data
COPY tests /app/tests

RUN python3 -m unittest discover -s tests \
    && chown -R 10001:10001 /app

USER 10001:10001

EXPOSE 8085

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
    CMD ["curl", "-fsS", "http://127.0.0.1:8085/healthz"]

ENTRYPOINT ["python3", "-B", "-m", "tess_dataset.server"]
