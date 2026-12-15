{{ config(materialized='view') }}

-- Grain: one row per segment: its most recent traffic reading, with the weather of its zone at
-- that slot. Feeds /segments/latest and the map. A view, so age_minutes is always "as of now".

WITH latest AS (
    SELECT DISTINCT ON (segment_id) *
    FROM {{ ref('silver_traffic_events') }}
    ORDER BY segment_id, slot_ts DESC
)

SELECT
    d.segment_id,
    d.segment_name,
    d.city,
    d.area,
    d.lat,
    d.lon,
    d.zone_id,

    l.slot_ts,
    l.slot_ts AT TIME ZONE '{{ var("local_tz") }}'                     AS slot_local,
    ROUND(EXTRACT(EPOCH FROM (NOW() - l.slot_ts)) / 60.0, 1)          AS age_minutes,
    -- one missed run (slot + 15 min + ~20 min to arrive) makes the reading stale
    (NOW() - l.slot_ts) > INTERVAL '35 minutes'                       AS is_stale,

    l.congestion_ratio,
    l.tti,
    l.delay_seconds,
    l.congestion_class,
    l.is_road_closed,
    l.confidence,

    w.temp_c,
    w.rain_1h_mm,
    w.is_raining,
    w.visibility_m,
    w.condition_code
FROM {{ ref('dim_segment') }} d
LEFT JOIN latest l
    ON l.segment_id = d.segment_id
LEFT JOIN {{ ref('silver_weather_events') }} w
    ON w.zone_id = d.zone_id
   AND w.slot_ts = l.slot_ts
