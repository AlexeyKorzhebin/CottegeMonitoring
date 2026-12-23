-- Eligible days are selected again on every run, so late telemetry is included.
__DAILY__, lowered AS (
    SELECT DISTINCT (ts AT TIME ZONE 'Europe/Moscow')::date AS setback
    FROM events WHERE house_id='house' AND ga LIKE '1/6/%'
      AND ts >= from_at AND ts < to_at AND type='knx.groupwrite'
      AND CASE WHEN value #>> '{}' ~ '^[0-9]+([.][0-9]+)?$' THEN (value #>> '{}')::numeric < 15 END
), eligible AS MATERIALIZED (
    SELECT day, outside AS x, day_kwh::float8 AS y FROM daily
    WHERE day_kwh > 0 AND day_source IS NULL AND fraction = 1
      AND inside BETWEEN 21.5 AND 24.5 AND room_swing <= 3
      AND outside BETWEEN -35 AND 10
      AND NOT EXISTS (SELECT 1 FROM lowered WHERE setback=day)
), fit AS (
    SELECT count(*) AS n, min(day) AS first_day, max(day) AS last_day,
           min(x) AS cold, max(x) AS warm, avg(x) AS mean_x, regr_sxx(y,x) AS sxx,
           regr_intercept(y,x) AS a, regr_slope(y,x) AS b
    FROM eligible
), validation AS (
    -- Leave-one-out error for simple linear regression via the diagonal of H.
    SELECT avg(abs((y - a - b*x) / nullif(1 - 1.0/n - (x-mean_x)^2/nullif(sxx,0),0))) AS mae,
           max(1.0/n + (x-mean_x)^2/nullif(sxx,0)) AS leverage
    FROM eligible CROSS JOIN fit
)
SELECT n,first_day,last_day,a,b,floor(cold),ceil(warm),mae
FROM fit CROSS JOIN validation
WHERE n >= 20 AND warm-cold >= 6 AND b < 0 AND a+b*ceil(warm) > 0
  AND mae <= 10 AND leverage < 0.95
