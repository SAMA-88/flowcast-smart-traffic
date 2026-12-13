{{
  config(
    materialized='incremental',
    unique_key='event_id',
    indexes=[{'columns': ['zone_id', 'slot_ts'], 'type': 'btree'}]
  )
}}

WITH ranked AS (
    SELECT
        event_id,
        zone_id,
        slot_ts,
        collected_at,
        loaded_at,
        temp_c,
        humidity,
        wind_ms,
        COALESCE(rain_1h_mm, 0.0) AS rain_1h_mm,
        visibility_m,
        condition_code,
        ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY loaded_at DESC) AS rn
    FROM {{ source('raw', 'weather_events') }}
    {% if is_incremental() %}
    WHERE loaded_at > (SELECT COALESCE(MAX(loaded_at), '1970-01-01'::timestamptz) FROM {{ this }}) - INTERVAL '1 hour'
    {% endif %}
)

SELECT
    event_id,
    zone_id,
    slot_ts,
    collected_at,
    loaded_at,
    ROUND(EXTRACT(EPOCH FROM (collected_at - slot_ts)) / 60.0, 1) AS lag_minutes,
    ROUND(EXTRACT(EPOCH FROM (loaded_at - slot_ts)) / 60.0, 1)    AS pipeline_lag_minutes,
    temp_c,
    humidity,
    wind_ms,
    rain_1h_mm,
    (rain_1h_mm > 0) AS is_raining,
    visibility_m,
    condition_code
FROM ranked
WHERE rn = 1
