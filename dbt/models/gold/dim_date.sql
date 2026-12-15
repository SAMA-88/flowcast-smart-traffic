-- Grain: one row per local (Cairo) calendar day, from the first collected day to 7 days ahead
-- (room for gold.predictions). Dimension for Power BI: relationship on local_date.
-- Public holidays are not included yet.

WITH bounds AS (
    SELECT
        COALESCE(MIN(local_date), CURRENT_DATE) AS first_day,
        (NOW() AT TIME ZONE '{{ var("local_tz") }}')::date + 7 AS last_day
    FROM {{ ref('fact_traffic_15m') }}
),

days AS (
    SELECT generate_series(b.first_day, b.last_day, INTERVAL '1 day')::date AS local_date
    FROM bounds b
)

SELECT
    local_date,
    EXTRACT(YEAR FROM local_date)::int     AS year,
    EXTRACT(MONTH FROM local_date)::int    AS month,
    TRIM(TO_CHAR(local_date, 'Month'))     AS month_name,
    EXTRACT(DAY FROM local_date)::int      AS day_of_month,
    EXTRACT(ISODOW FROM local_date)::int   AS day_of_week,      -- 1 = Monday ... 7 = Sunday
    TRIM(TO_CHAR(local_date, 'Day'))       AS day_name,
    EXTRACT(ISODOW FROM local_date) IN (5, 6) AS is_weekend,    -- Egypt: Friday + Saturday
    EXTRACT(WEEK FROM local_date)::int     AS iso_week,
    DATE_TRUNC('week', local_date)::date   AS week_start         -- Monday
FROM days
