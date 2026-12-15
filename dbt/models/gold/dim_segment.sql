-- Grain: one row per monitored segment (config/segments.yml). Dimension for Power BI
-- (relationship on segment_id to fact_traffic_15m and kpi_segment_daily) and for the map.

WITH frc AS (
    -- the road class TomTom most often reports for the point (FRC0 = motorway ... FRC6 = local)
    SELECT segment_id, MODE() WITHIN GROUP (ORDER BY frc) AS frc
    FROM {{ ref('silver_traffic_events') }}
    WHERE frc IS NOT NULL
    GROUP BY segment_id
)

SELECT
    s.segment_id,
    s.name                                       AS segment_name,
    s.city,
    s.area,
    ROUND(ST_Y(s.geog::geometry)::numeric, 6)    AS lat,
    ROUND(ST_X(s.geog::geometry)::numeric, 6)    AS lon,
    sz.nearest_zone_id                           AS zone_id,
    sz.nearest_zone_name                         AS zone_name,
    sz.distance_km                               AS zone_distance_km,
    f.frc
FROM {{ source('ref', 'dim_segment') }} s
JOIN {{ ref('silver_segment_zones') }} sz
    ON sz.segment_id = s.segment_id
LEFT JOIN frc f
    ON f.segment_id = s.segment_id
