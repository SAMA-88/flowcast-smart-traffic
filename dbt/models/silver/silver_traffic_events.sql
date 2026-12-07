{{
  config(
    materialized='incremental',
    unique_key='event_id',
    indexes=[{'columns': ['segment_id', 'slot_ts'], 'type': 'btree'}]
  )
}}

WITH ranked AS (
    SELECT
        t.event_id,
        t.segment_id,
        sz.nearest_zone_id AS zone_id,
        t.slot_ts,
        t.collected_at,
        t.frc,
        COALESCE(t.road_closure, false) AS is_road_closed,
        t.confidence,
        t.current_speed,
        t.free_flow_speed,
        t.current_travel_time,
        t.free_flow_travel_time,
        ROW_NUMBER() OVER (PARTITION BY t.event_id ORDER BY t.loaded_at DESC) AS rn
    FROM {{ source('raw', 'traffic_events') }} t
    LEFT JOIN {{ ref('silver_segment_zones') }} sz ON t.segment_id = sz.segment_id
    {% if is_incremental() %}
    WHERE t.slot_ts > (SELECT COALESCE(MAX(slot_ts), '{{ var("collection_start") }}'::timestamptz) FROM {{ this }}) - INTERVAL '1 hour'
    {% endif %}
)

SELECT
    event_id,
    segment_id,
    zone_id,
    slot_ts,
    collected_at,
    frc,
    is_road_closed,
    confidence,
    CASE WHEN free_flow_speed > 0 THEN ROUND((current_speed / free_flow_speed)::numeric, 4) ELSE NULL END AS congestion_ratio,
    CASE WHEN current_speed > 0 AND free_flow_speed > 0 THEN ROUND((free_flow_speed / current_speed)::numeric, 4) ELSE NULL END AS tti,
    GREATEST(COALESCE(current_travel_time, 0) - COALESCE(free_flow_travel_time, 0), 0) AS delay_seconds,
    CASE
        WHEN is_road_closed THEN 'closed'
        WHEN free_flow_speed IS NULL OR free_flow_speed <= 0 OR current_speed IS NULL THEN 'unknown'
        WHEN (current_speed / free_flow_speed) >= {{ var('class_threshold_low') }} THEN 'low'
        WHEN (current_speed / free_flow_speed) >= {{ var('class_threshold_medium') }} THEN 'medium'
        ELSE 'high'
    END AS congestion_class
FROM ranked
WHERE rn = 1
