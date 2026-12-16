-- Percentages must stay between 0 and 100.
SELECT *
FROM {{ ref('data_completeness_daily') }}
WHERE completeness_pct NOT BETWEEN 0 AND 100
   OR low_confidence_pct NOT BETWEEN 0 AND 100
   OR weather_completeness_pct NOT BETWEEN 0 AND 100
