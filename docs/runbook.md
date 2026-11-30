# Runbook

Fill in each row as the system is built. One row per alert.

| Symptom | First check | Fix | Owner |
|---|---|---|---|
| No new events for 20 min | Collector job execution history and logs (Log Analytics `ContainerAppConsoleLogs_CL`) | | DE1 |
| Events in the queue but not in `raw` | Loader job executions, active message count on the queue | | DE1 + DE2 |
| Messages in a dead-letter queue | Peek one in Service Bus Explorer, read `DeadLetterReason`, compare with `infra/schemas/` | | DE2 |
| TomTom / OpenWeather HTTP 429 or 403 | Daily quota used, key still valid in Key Vault | | DE1 |
| dbt test or source freshness failed | dbt job logs: failed test name and its compiled SQL | | DE2 |
| PostgreSQL CPU or storage high | Portal → Metrics, `pg_stat_statements` slowest queries, raw cleanup cron ran (`cron.job_run_details`) | | DE1 + DE2 |
| Budget alert | Cost Management → Cost analysis grouped by resource | | DE1 + DA2 |
| Subscription disabled / credit ran out | Portal → Subscriptions → status, remaining credit (Azure Sponsorships page for Students) | Follow **Plan B** below | DE1 |
| Backup missing or older than 1 day | Task Scheduler history on the backup PC, newest file in the backup folder | Run `scripts/backup_db.py` by hand, fix the schedule | DE2 |

## Plan B: the Azure subscription is disabled

Goal: back to collecting within 1 hour, and no derived data lost.
Practise it once in week 1 (the timeline's "Rebuild test").

Prepared in advance:

- A **second, empty Azure for Students subscription** from another teammate (DE2 or DS).
- `scripts/backup_db.py` running every night at 03:00 UTC into a synced folder (OneDrive / Google Drive).
- The collector can run on a laptop with `SINK=file`.

Steps, in order:

1. **DE1 · keep collecting.** Start the collector on a laptop: `SINK=file python -m collector.main` every 15 min
   (Task Scheduler). Slots that are not collected cannot be fetched later.
2. **DE1 · rebuild the infrastructure** in the backup subscription:
   new `terraform.tfvars` (`subscription_id`), new state storage account, `terraform init` with its
   backend config, `terraform apply`.
3. **DA1 · secrets:** `az keyvault secret set` for the TomTom and OpenWeather keys in the new Key Vault.
4. **DE2 · database:** `psql -f infra/sql/001_raw_tables.sql`, then
   `python scripts/restore_db.py --from <backup folder>` (silver, gold, ref).
5. **DE1 · backfill:** `python scripts/backfill_events.py` sends the laptop's JSON files to the new queues.
6. **DE2 · rebuild models:** `dbt build --target prod`. Check that the gold row counts match the day before.
7. **DE1 · switch back:** stop the laptop collector, check the Azure collector job for 2 runs in a row.
8. **Everyone:** update `.env` (new `PG_HOST`), Power BI data source, and the API URL in the demo notes.

## Restore a backup locally

Gives a teammate real data on Docker Postgres:

```bash
docker compose up -d                       # local PostGIS
psql -f infra/sql/001_raw_tables.sql       # skip the pg_cron part locally
python scripts/restore_db.py --from "<backup folder>"
```
