-- fact_traffic_15m must have exactly one row per segment per slot.
SELECT segment_id, slot_ts, COUNT(*) AS n
FROM {{ ref('fact_traffic_15m') }}
GROUP BY segment_id, slot_ts
HAVING COUNT(*) > 1
