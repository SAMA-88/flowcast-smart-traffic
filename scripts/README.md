# scripts

One-off helpers, run from a laptop.

| Script | Purpose | Owner | When |
|---|---|---|---|
| `probe_segments.py` | Call TomTom for each point in `config/segments.yml` and export the returned roads as GeoJSON, to check them on geojson.io | DA1 | D1 morning |
| `load_reference.py` | Load `config/*.yml` into `ref.dim_segment` and `ref.dim_zone` (PostGIS `geography(Point, 4326)`) | DE2 | D1-D2, and after any config change |
| `backup_db.py` | Nightly `pg_dump` of `silver`, `gold`, `ref` (not raw) to a synced folder, keeps 14 days | DE2 | Every night 03:00 UTC |
| `restore_db.py` | Restore the latest (or a chosen) backup into any Postgres: plan B or local Docker | DE2 | See `docs/runbook.md` |
| `backfill_events.py` | Send JSON lines collected locally (`SINK=file`) to the Service Bus queues once | DE1 | When the subscription is ready |

Output files go to `scripts/out/` (ignored by git).

Backup and restore need the PostgreSQL client tools (`pg_dump`, `pg_restore`) on PATH.
