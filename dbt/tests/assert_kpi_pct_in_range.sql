-- KPI percentages must stay between 0 and 100, and the class mix must add up to ~100.
SELECT *
FROM {{ ref('kpi_segment_daily') }}
WHERE completeness_pct NOT BETWEEN 0 AND 100
   OR high_congestion_pct NOT BETWEEN 0 AND 100
   OR ABS(high_congestion_pct + medium_congestion_pct + low_congestion_pct - 100) > 0.5
