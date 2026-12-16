-- Grain: one row per local (Cairo) day. Daily data-quality summary for DA1's check
-- (docs/data_checks.md). Built on fact_traffic_15m, so missing slots are counted, not lost.
-- Today is a partial day: "expected" only counts slots that were due by the last run.

WITH per_segment AS (
    SELECT
        local_date,
        segment_id,
        COUNT(*) FILTER (WHERE has_reading) AS present
    FROM {{ ref('fact_traffic_15m') }}
    GROUP BY local_date, segment_id
),

segments AS (
    SELECT local_date, COUNT(*) FILTER (WHERE present = 0) AS segments_without_data
    FROM per_segment
    GROUP BY local_date
),

weather AS (
    -- weather is per zone, not per segment: count each zone-slot once
    SELECT
        local_date,
        COUNT(*)                            AS weather_expected,
        COUNT(*) FILTER (WHERE has_weather) AS weather_present
    FROM (
        SELECT DISTINCT local_date, zone_id, slot_ts, has_weather
        FROM {{ ref('fact_traffic_15m') }}
    ) z
    GROUP BY local_date
)

SELECT
    f.local_date,
    COUNT(DISTINCT f.slot_ts)                     AS slots,
    COUNT(*)                                      AS expected_readings,
    COUNT(*) FILTER (WHERE f.has_reading)         AS present_readings,
    COUNT(*) FILTER (WHERE NOT f.has_reading)     AS missing_readings,
    ROUND(100.0 * COUNT(*) FILTER (WHERE f.has_reading) / COUNT(*), 1) AS completeness_pct,

    s.segments_without_data,

    COUNT(*) FILTER (WHERE f.confidence < {{ var('low_confidence_threshold') }}) AS low_confidence_readings,
    ROUND(100.0 * COUNT(*) FILTER (WHERE f.confidence < {{ var('low_confidence_threshold') }})
          / NULLIF(COUNT(*) FILTER (WHERE f.has_reading), 0), 1)               AS low_confidence_pct,

    COUNT(*) FILTER (WHERE f.lag_minutes > {{ var('delayed_after_minutes') }}) AS delayed_readings,
    MAX(f.lag_minutes)                            AS max_lag_minutes,
    COUNT(*) FILTER (WHERE f.is_road_closed)      AS closed_readings,

    w.weather_expected,
    w.weather_present,
    ROUND(100.0 * w.weather_present / NULLIF(w.weather_expected, 0), 1) AS weather_completeness_pct
FROM {{ ref('fact_traffic_15m') }} f
JOIN segments s ON s.local_date = f.local_date
LEFT JOIN weather w ON w.local_date = f.local_date
GROUP BY f.local_date, s.segments_without_data, w.weather_expected, w.weather_present
