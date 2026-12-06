FROM mcr.microsoft.com/mirror/docker/library/ubuntu@sha256:c35e29c9450151419d9448b0fd75374fec4fff364a27f176fb458d472dfc9e54
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 python3-openpyxl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY extract_xlsx_worker.py /app/extract_xlsx_worker.py
USER 65534:65534
ENTRYPOINT ["python3", "-B", "/app/extract_xlsx_worker.py"]
