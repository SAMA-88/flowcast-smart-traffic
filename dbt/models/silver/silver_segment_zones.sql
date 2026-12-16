{{ config(materialized='table') }}

SELECT DISTINCT ON (s.segment_id)
    s.segment_id,
    s.name AS segment_name,
    s.city,
    s.area,
    z.zone_id AS nearest_zone_id,
    z.name AS nearest_zone_name,
    ROUND((ST_Distance(s.geog, z.geog) / 1000.0)::numeric, 2) AS distance_km
FROM {{ source('ref', 'dim_segment') }} s
CROSS JOIN {{ source('ref', 'dim_zone') }} z
ORDER BY s.segment_id, ST_Distance(s.geog, z.geog) ASC
