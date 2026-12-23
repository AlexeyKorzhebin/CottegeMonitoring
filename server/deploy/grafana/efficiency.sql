-- One row per visible Moscow day. The same meter windows and monthly tariff
-- position are used by Electricity, including when a boundary clips a day.
WITH days AS MATERIALIZED (
__DAYS__
), readings AS (
    SELECT e.ts, e.ga,
        CASE WHEN e.ga = '34/1/5' THEN substring(e.value #>> '{}' FROM 'Температура улицы: (-?[0-9]+[.]?[0-9]*)')
             WHEN e.value #>> '{}' ~ '^-?[0-9]+([.][0-9]+)?$' THEN e.value #>> '{}' END::double precision AS temp,
        CASE WHEN e.ga = '34/1/5' THEN substring(e.value #>> '{}' FROM 'Мощность: ([0-9]+)')::double precision END AS watts
    FROM events e
    WHERE e.house_id = 'house' AND e.type IN ('knx.groupwrite','knx.groupresponse')
      AND e.ga IN ('34/1/5','32/5/1','33/1/4','33/1/7','33/1/10','33/1/13','33/1/16','33/1/22','33/1/28','33/1/31')
      AND e.ts >= ($__timeFrom())::timestamptz - interval '2 hours'
      AND e.ts < least(($__timeTo())::timestamptz, now())
    UNION ALL
    SELECT bucket_start, ga, value, NULL
    FROM lm_trend_archive_samples
    WHERE house_id = 'house' AND ga = '32/5/1' AND resolution_seconds = 1800
      AND bucket_end > $__timeFrom() AND bucket_start < $__timeTo()
), spans AS (
    SELECT *, least(lead(ts) OVER (PARTITION BY ga ORDER BY ts),
          ts + CASE WHEN ga LIKE '33/%' THEN interval '2 hours' ELSE interval '1 hour' END) AS until_ts
    FROM readings
), pieces AS (
    -- Each bounded measurement intersects at most two calendar days.
    SELECT s.*, (s.ts AT TIME ZONE 'Europe/Moscow')::date AS day FROM spans s
    UNION ALL
    SELECT s.*, (s.until_ts AT TIME ZONE 'Europe/Moscow')::date FROM spans s
    WHERE (s.ts AT TIME ZONE 'Europe/Moscow')::date <> (s.until_ts AT TIME ZONE 'Europe/Moscow')::date
), weighted AS (
    SELECT day, ga, temp, watts, extract(epoch FROM least(hi, until_ts) - greatest(lo, ts))::float8 AS sec,
           extract(epoch FROM hi - lo)::float8 AS duration
    FROM pieces JOIN days USING (day) WHERE ts < hi AND until_ts > lo
), sensors AS (
    SELECT day, ga,
           CASE WHEN sum(sec) FILTER (WHERE temp IS NOT NULL) >= 0.9 * max(duration)
                THEN sum(sec*temp) / sum(sec) FILTER (WHERE temp IS NOT NULL) END AS t,
           CASE WHEN sum(sec) FILTER (WHERE watts IS NOT NULL) >= 0.98 * max(duration)
                THEN sum(sec*watts) / 3600000 END AS heating
    FROM weighted GROUP BY day, ga
), weather AS (
    SELECT day, coalesce(max(t) FILTER (WHERE ga = '34/1/5'), max(t) FILTER (WHERE ga = '32/5/1')) AS outside,
           CASE WHEN count(t) FILTER (WHERE ga LIKE '33/%') = 8 THEN avg(t) FILTER (WHERE ga LIKE '33/%') END AS inside,
           max(heating) AS heating
    FROM sensors GROUP BY day
), daily AS (
    SELECT d.*, w.*, extract(epoch FROM hi-lo)/86400 AS fraction
    FROM days d LEFT JOIN LATERAL (SELECT outside, inside, heating FROM weather WHERE weather.day=d.day) w ON true
), estimates AS (
    SELECT *, CASE WHEN outside BETWEEN -9 AND 5
                   THEN (75.7062639 - 3.84920627 * outside::numeric) * fraction END AS forecast,
           first_value(prior_kwh) OVER (PARTITION BY month ORDER BY day) AS before_period
    FROM daily
), charges AS (
    SELECT *, before_period + sum(forecast) OVER (PARTITION BY month ORDER BY day) AS after_estimate
    FROM estimates
), result AS (
    SELECT *, (__AFTER__) - (__BEFORE__) AS forecast_rub,
           fraction >= 0.99998 AND day_kwh > forecast + greatest(15,forecast*0.15) AS excess
    FROM charges
)
SELECT to_char(day,'DD.MM.YYYY') AS label, day_kwh, day_source, outside, inside, fraction,
       forecast, excess, CASE WHEN heating BETWEEN 0 AND day_kwh THEN heating END AS heat,
       CASE WHEN count(day_kwh) OVER () = count(*) OVER () THEN sum(day_kwh) OVER () END AS actual_total,
       CASE WHEN count(forecast) OVER () = count(*) OVER () THEN sum(forecast) OVER () END AS normal_total,
       CASE WHEN count(forecast-day_kwh) OVER () = count(*) OVER () THEN sum(forecast-day_kwh) OVER () END AS saved,
       CASE WHEN count(forecast_rub-day_rub) OVER () = count(*) OVER () THEN sum(forecast_rub-day_rub) OVER () END AS saved_rub
FROM result ORDER BY day
