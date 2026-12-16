# dbt image. Build from the REPO ROOT:
#   docker build -f dbt/Dockerfile -t flowcast-dbt .
# Runs: dbt build --target prod, then source freshness. Needs PG_HOST, PG_USER=dbt, PG_PASSWORD.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DBT_PROFILES_DIR=/app/dbt

WORKDIR /app/dbt
COPY dbt/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 10001 app && chown app:app /app/dbt
COPY --chown=app:app dbt/ .
USER app
RUN PG_HOST=build PG_USER=build PG_PASSWORD=build dbt parse
CMD ["sh", "-c", "dbt build --target prod && dbt source freshness --target prod"]
