# loader

Container Apps Job with an **event trigger**: it starts when a Service Bus queue has messages
and stops when the queues are empty. It replaces the BigQuery subscription of the GCP design.
Owner: **DE1 + DE2** · Due: **D1**

What one run does:

1. Receive a batch (up to 100) from `traffic-events` and `weather-events`.
2. Validate each body against `infra/schemas/*.schema.json`.
3. `INSERT ... ON CONFLICT (event_id) DO NOTHING` into `raw.traffic_events` / `raw.weather_events`,
   with `message_id` and `enqueued_time` from the message.
4. Complete the messages after the transaction commits. Invalid body = dead-letter it with a reason.
   Database error = abandon it (Service Bus retries, and dead-letters after 10 deliveries).

Auth: managed identity for Service Bus (Data Receiver). Postgres password comes from Key Vault.

- Code: `src/loader/main.py` · Tests: `tests/` (fake Service Bus and database, no Azure needed)
- Image: `Dockerfile` (build from the repo root), pushed to `ghcr.io/<owner>/flowcast-loader`
  by `.github/workflows/images.yml`
- Columns come from the JSON Schema (`additionalProperties: false`), plus `message_id` and
  `enqueued_time`. A test checks they match the tables in `infra/sql/001_raw_tables.sql`.
- A message can arrive twice (complete after commit, at-least-once delivery). The primary key on
  `event_id` and `ON CONFLICT DO NOTHING` keep one row.

## Test against a local database

`tests/test_loader_db.py` runs the real INSERT against the Docker PostGIS (Service Bus is still
faked). It is skipped unless `PG_TEST_HOST` is set, so CI does not need a database.

```powershell
docker compose up -d --wait
Get-Content infra/sql/001_raw_tables.sql | docker compose exec -T db psql -U flowcast -d flowcast
pip install "psycopg[binary]==3.2.3"
$env:PG_TEST_HOST = "localhost"; pytest loader/tests/test_loader_db.py -v
```

The pg_cron lines fail locally (not in the image); the tables are still created.

## Environment variables

| Variable | Required | Example |
|---|---|---|
| `SERVICEBUS_NAMESPACE` | yes | `sb-flowcast.servicebus.windows.net` (short name also works) |
| `PG_HOST` | yes | `flowcast-sql-2026.postgres.database.azure.com` |
| `PG_USER` | yes | the loader's own database user |
| `PG_PASSWORD` | yes | Key Vault reference, never in code |
| `PG_DATABASE` | no (default `flowcast`) | |
| `PG_SSLMODE` | no (default `require`) | `disable` for a local Docker Postgres |
| `BATCH_SIZE` / `MAX_WAIT_S` | no (default `100` / `5`) | |

Exit code 1 when a variable is missing or a database insert failed (the job run shows as failed).

## Infra still needed (DE1, `jobs.tf`)

- Event trigger: KEDA `azure-servicebus` scale rule on each queue, `messageCount = 1`,
  authenticated with the loader's managed identity.
- Role: **Azure Service Bus Data Receiver** on the namespace for that identity.
- Database user for the loader with `INSERT` on `raw.traffic_events` and `raw.weather_events`
  and `USAGE` on schema `raw`, nothing more.
