# collector

Container Apps Job with a cron trigger (`*/15 * * * *`). Owner: **DE1 + DE2** · Due: **D1**

- Code: `src/collector/` (start in `main.py`, it lists the steps and rules)
- Tests: `tests/`
- Image: `Dockerfile` (build from the repo root). GitHub Actions (`.github/workflows/images.yml`)
  builds it on every PR and pushes `ghcr.io/<owner>/flowcast-collector:<sha>` and `:latest` from `main`

Local run without Azure: `SINK=file` writes events as JSON lines to `scripts/out/events/`
instead of sending them to Service Bus. Use it to start collecting before the subscription is ready,
then send the files to the queue once (backfill).

## Environment variables

| Variable | Required | Example |
|---|---|---|
| `TOMTOM_API_KEY` | yes | from Key Vault |
| `OPENWEATHER_API_KEY` | yes | from Key Vault |
| `SINK` | no (default `servicebus`) | `file` for a local run |
| `SERVICEBUS_NAMESPACE` | when `SINK` is not `file` | `sb-flowcast.servicebus.windows.net` |

| `SLOT_TS` | no (default: current slot) | `2026-11-30T10:15:00Z` |

`SERVICEBUS_NAMESPACE` should be the full hostname. A short name such as `sb-flowcast`
also works: the collector appends `.servicebus.windows.net` when it is missing.

## Slots and re-runs

Each run rounds its start time down to the 15-minute boundary in UTC (a run that starts at
10:24 gets slot 10:15), and every event_id uses that slot.

`SLOT_TS` forces the slot, for a manual re-run of a missed slot. It must have a timezone, sit on a
15-minute boundary and not be in the future, otherwise the run stops before calling any API.
TomTom and OpenWeather only return current values, so a re-run stores what the roads look like
now under the old slot. `collected_at` records the real read time; dbt can flag rows where
`collected_at - slot_ts` is large. A slot that is already in the database is not overwritten
(the loader inserts with `ON CONFLICT DO NOTHING`).
