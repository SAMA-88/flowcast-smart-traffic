# Loader image. Build from the REPO ROOT (it needs infra/schemas/):
#   docker build -f loader/Dockerfile -t flowcast-loader .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/loader/src

WORKDIR /app
COPY loader/requirements.txt loader/requirements.txt
RUN pip install --no-cache-dir -r loader/requirements.txt

# Same layout as the repo, so main.py finds infra/schemas/ (REPO_ROOT = /app).
COPY loader/src loader/src
COPY infra/schemas infra/schemas

RUN useradd --create-home --uid 10001 app
USER app

CMD ["python", "-m", "loader.main"]
