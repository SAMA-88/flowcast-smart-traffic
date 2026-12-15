# dbt

SQL transformations in Azure Database for PostgreSQL, run every 15 minutes (+5 min after the
collector) by a Container Apps Job. Owner: **DE2** (models) + **DA1** (KPI definitions) · Due: silver **D5**, gold **D7**

| Path | Contents |
|---|---|
| `models/sources.yml` | `raw.traffic_events`, `raw.weather_events`, `ref.dim_segment`, `ref.dim_zone`, plus source freshness (< 20 min) |
| `models/silver/` | Dedupe on `event_id`, nearest zone (PostGIS `ST_Distance`), derived values only (ratio, TTI, delay, class, lag) |
| `models/gold/` | `fact_traffic_15m` (segment × slot spine, explicit gaps), `kpi_segment_daily`, `data_completeness_daily`, `segment_latest` (view), `dim_segment`, `dim_date` |
| `tests/` | Singular tests (grain = one row per key, percentages in 0-100). Generic tests (`not_null`, `unique`, `accepted_values`) go in each model's `.yml` |
| `dbt_project.yml` `vars` | Shared constants: timezone, class thresholds, data-quality cut-offs (DA1 confirms) |

Silver and gold keep **derived values only** (ratio, delay, TTI), never raw TomTom speeds.

## Run locally

```bash
pip install -r dbt/requirements.txt
cd dbt
# PG_HOST, PG_USER, PG_PASSWORD from .env; DBT_SCHEMA=dev_<yourname> so you never touch prod
dbt parse                      # no database needed: checks Jinja, refs and YAML
dbt build --profiles-dir .     # run models + tests against your dev schemas
dbt source freshness --profiles-dir .
```

In Azure the job runs `dbt source freshness && dbt build --target prod`.

## Postgres notes

- Timestamps are `timestamptz` and stored in UTC. Convert with `AT TIME ZONE '{{ var("local_tz") }}'` only in gold views or BI.
- Incremental models (silver): `unique_key='event_id'` and filter on **`loaded_at`**, not `slot_ts`:
  `loaded_at > (select max(loaded_at) from {{ this }}) - interval '1 hour'`. Late rows (backfill, loader
  catching up) have old slots but a new `loaded_at`, so they are still picked up before pg_cron deletes
  raw traffic (24 h). After adding a column to an incremental model, run once with `--full-refresh`.
- Gold models are small tables rebuilt every run (15 segments × 96 slots a day).
- Schema names (`macros/generate_schema_name.sql`): prod builds into `silver` / `gold`; dev builds into
  `<DBT_SCHEMA>_silver` / `<DBT_SCHEMA>_gold`, e.g. `dev_sama_gold`.
- B1ms is 1 vCore and 2 GB RAM: index `(segment_id, slot_ts)` in silver and gold, and avoid full scans of raw.
