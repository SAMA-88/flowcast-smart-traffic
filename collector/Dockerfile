# Collector image. Build from the REPO ROOT (it needs config/ and infra/schemas/):
#   docker build -f collector/Dockerfile -t flowcast-collector .
# Run locally without Azure:
#   docker run --rm -e SINK=file -e TOMTOM_API_KEY=... -e OPENWEATHER_API_KEY=... flowcast-collector
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/collector/src

WORKDIR /app
COPY collector/requirements.txt collector/requirements.txt
RUN pip install --no-cache-dir -r collector/requirements.txt

# Same layout as the repo, so main.py finds config/ and infra/schemas/ (REPO_ROOT = /app).
COPY collector/src collector/src
COPY config config
COPY infra/schemas infra/schemas

RUN useradd --create-home --uid 10001 app
USER app

CMD ["python", "-m", "collector.main"]
