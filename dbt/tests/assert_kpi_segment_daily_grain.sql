-- kpi_segment_daily must have exactly one row per segment per day.
SELECT segment_id, local_date, COUNT(*) AS n
FROM {{ ref('kpi_segment_daily') }}
GROUP BY segment_id, local_date
HAVING COUNT(*) > 1
