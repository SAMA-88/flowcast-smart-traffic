{{
  config(
    indexes=[{'columns': ['segment_id', 'slot_ts'], 'unique': True}]
  )
}}

-- Grain: one row per segment per 15-minute slot, from the first collected slot to the last
-- slot that should have arrived by now. Missing readings are real rows with has_reading = false,
-- so gaps show up in the dashboard and in the ML calendar instead of silently disappearing.

WITH bounds AS (
    SELECT
        MIN(slot_ts) AS first_slot,
        -- A slot is due ~20 min after it starts (collector at :00, loader, dbt at :05).
        -- GREATEST keeps the newest slot if it already arrived early.
        GREATEST(
            MAX(slot_ts),
            date_bin(INTERVAL '15 minutes', NOW() - INTERVAL '20 minutes', TIMESTAMPTZ '2000-01-01 00:00:00+00')
        ) AS last_slot
    FROM {{ ref('silver_traffic_events') }}
),

time_spine AS (
    SELECT generate_series(b.first_slot, b.last_slot, INTERVAL '15 minutes') AS slot_ts
    FROM bounds b
),

expected_slots AS (
    SELECT
        s.segment_id,
        s.segment_name,
        s.city,
        s.area,
        s.nearest_zone_id AS zone_id,
        t.slot_ts,
        t.slot_ts AT TIME ZONE '{{ var("local_tz") }}' AS slot_local
    FROM {{ ref('silver_segment_zones') }} s
    CROSS JOIN time_spine t
)

SELECT
    -- keys and segment info
    e.segment_id,
    e.segment_name,
    e.city,
    e.area,
    e.zone_id,
    e.slot_ts,

    -- Cairo local time (stored UTC everywhere else)
    e.slot_local,
    e.slot_local::date                        AS local_date,
    EXTRACT(HOUR FROM e.slot_local)::int      AS local_hour,
    EXTRACT(ISODOW FROM e.slot_local)::int    AS local_day_of_week,  -- 1 = Monday ... 7 = Sunday
    EXTRACT(ISODOW FROM e.slot_local) IN (5, 6) AS is_weekend,       -- Egypt: Friday + Saturday

    -- availability flags
    (t.event_id IS NOT NULL) AS has_reading,
    (w.event_id IS NOT NULL) AS has_weather,

    -- traffic (same column names as silver)
    t.event_id AS traffic_event_id,
    t.congestion_ratio,
    t.tti,
    t.delay_seconds,
    t.congestion_class,
    t.is_road_closed,
    t.confidence,
    t.lag_minutes,
    t.pipeline_lag_minutes,

    -- weather of the segment's nearest zone
    w.event_id AS weather_event_id,
    w.temp_c,
    w.humidity,
    w.wind_ms,
    w.rain_1h_mm,
    w.is_raining,
    w.visibility_m,
    w.condition_code

-- silver is already unique per event_id = segment + slot, so plain joins keep the grain
FROM expected_slots e
LEFT JOIN {{ ref('silver_traffic_events') }} t
    ON t.segment_id = e.segment_id
   AND t.slot_ts = e.slot_ts
LEFT JOIN {{ ref('silver_weather_events') }} w
    ON w.zone_id = e.zone_id
   AND w.slot_ts = e.slot_ts
