# Daily Data Checks – Flowcast

DA1 owns this file. Run the daily query every morning and add one row.

Expected: **15 segments × 96 slots = 1440** traffic readings per full day.

## Daily query (from gold)

`gold.data_completeness_daily` computes the whole row (rebuilt by dbt every 15 minutes).
Run it with your read-only user, e.g. in psql or Power BI:

```sql
SELECT local_date,
       present_readings || ' / ' || expected_readings AS total_slots,
       completeness_pct,
       segments_without_data   AS missing_segments,
       low_confidence_pct,                       -- % of readings with confidence < 0.7
       delayed_readings,                         -- API called > 5 min after the slot
       weather_completeness_pct
FROM gold.data_completeness_daily
ORDER BY local_date DESC
LIMIT 7;
```

Per segment for one day (which roads are missing):

```sql
SELECT segment_id, segment_name, completeness_pct, avg_congestion_ratio, worst_hour
FROM gold.kpi_segment_daily
WHERE local_date = CURRENT_DATE - 1
ORDER BY completeness_pct;
```

Thresholds are dbt vars in `dbt/dbt_project.yml` (`low_confidence_threshold`, `delayed_after_minutes`,
`min_completeness_pct`). They are DE proposals: DA1 confirms or changes them by PR.
Red flags: completeness < 95%, any missing segment, low confidence > 30% of readings.
To check that probe points sit on the intended road, run `scripts/probe_segments.py`.

| Date (Cairo) | Total slots | Missing segments | Low confidence (>30%) | Delayed | Notes |
|--------------|-------------|------------------|-----------------------|---------|-------|
| 2026-12-06   | -           | -                | -                     | -       | First check (Day 3) |