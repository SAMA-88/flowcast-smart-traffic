{{
  config(
    indexes=[{'columns': ['segment_id', 'local_date'], 'unique': True}]
  )
}}

-- Grain: one row per segment per local (Cairo) day. Daily congestion KPIs for the dashboard
-- and the /kpis endpoint. Built on fact_traffic_15m, so every day knows how many slots it missed.
-- Averages use readings only, and skip closed-road readings (closure is counted on its own).
-- Check is_complete_day before comparing days: a day with few readings can look better than it was.

WITH open_road AS (
    -- readings that describe moving traffic
    SELECT *
    FROM {{ ref('fact_traffic_15m') }}
    WHERE has_reading AND NOT COALESCE(is_road_closed, false)
),

hourly AS (
    SELECT segment_id, local_date, local_hour, AVG(congestion_ratio) AS avg_ratio
    FROM open_road
    WHERE congestion_ratio IS NOT NULL
    GROUP BY segment_id, local_date, local_hour
),

worst_hour AS (
    -- the hour with the lowest average ratio (= slowest traffic) per segment and day
    SELECT DISTINCT ON (segment_id, local_date)
        segment_id, local_date, local_hour AS worst_hour, avg_ratio AS worst_hour_avg_ratio
    FROM hourly
    ORDER BY segment_id, local_date, avg_ratio ASC, local_hour ASC
),

daily AS (
    SELECT
        f.segment_id,
        f.segment_name,
        f.city,
        f.area,
        f.local_date,
        BOOL_OR(f.is_weekend)                                       AS is_weekend,

        -- coverage
        COUNT(*)                                                    AS slots_expected,
        COUNT(*) FILTER (WHERE f.has_reading)                       AS slots_with_reading,
        COUNT(*) FILTER (WHERE f.is_road_closed)                    AS closed_slots,

        -- congestion (open road only)
        AVG(f.congestion_ratio) FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS avg_congestion_ratio,
        MIN(f.congestion_ratio) FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS min_congestion_ratio,
        AVG(f.tti)              FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS avg_tti,
        MAX(f.tti)              FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS max_tti,
        AVG(f.delay_seconds)    FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS avg_delay_seconds,
        MAX(f.delay_seconds)    FILTER (WHERE f.has_reading AND NOT COALESCE(f.is_road_closed, false)) AS max_delay_seconds,

        -- class mix: share of classified readings (low + medium + high)
        COUNT(*) FILTER (WHERE f.congestion_class IN ('low', 'medium', 'high')) AS classified_slots,
        COUNT(*) FILTER (WHERE f.congestion_class = 'high')         AS high_slots,
        COUNT(*) FILTER (WHERE f.congestion_class = 'medium')       AS medium_slots,
        COUNT(*) FILTER (WHERE f.congestion_class = 'low')          AS low_slots,

        -- weather context
        COUNT(*) FILTER (WHERE f.is_raining)                        AS rainy_slots
    FROM {{ ref('fact_traffic_15m') }} f
    GROUP BY f.segment_id, f.segment_name, f.city, f.area, f.local_date
)

SELECT
    d.segment_id,
    d.segment_name,
    d.city,
    d.area,
    d.local_date,
    d.is_weekend,

    d.slots_expected,
    d.slots_with_reading,
    ROUND(100.0 * d.slots_with_reading / d.slots_expected, 1)                  AS completeness_pct,
    (100.0 * d.slots_with_reading / d.slots_expected) >= {{ var('min_completeness_pct') }} AS is_complete_day,
    d.closed_slots,

    ROUND(d.avg_congestion_ratio, 4)                                           AS avg_congestion_ratio,
    ROUND(d.min_congestion_ratio, 4)                                           AS min_congestion_ratio,
    ROUND(d.avg_tti, 4)                                                        AS avg_tti,
    ROUND(d.max_tti, 4)                                                        AS max_tti,
    ROUND(d.avg_delay_seconds, 1)                                              AS avg_delay_seconds,
    d.max_delay_seconds,

    ROUND(100.0 * d.high_slots   / NULLIF(d.classified_slots, 0), 1)           AS high_congestion_pct,
    ROUND(100.0 * d.medium_slots / NULLIF(d.classified_slots, 0), 1)           AS medium_congestion_pct,
    ROUND(100.0 * d.low_slots    / NULLIF(d.classified_slots, 0), 1)           AS low_congestion_pct,

    w.worst_hour,
    ROUND(w.worst_hour_avg_ratio, 4)                                           AS worst_hour_avg_ratio,

    d.rainy_slots
FROM daily d
LEFT JOIN worst_hour w
    ON w.segment_id = d.segment_id
   AND w.local_date = d.local_date
