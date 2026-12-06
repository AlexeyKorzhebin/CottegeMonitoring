WITH channels(channel, ga) AS (
  VALUES ('Мощность', '35/1/20'), ('Ток', '35/1/21'),
         ('Напряжение', '35/1/22'), ('Энергия', '35/1/23')
), latest AS (
  SELECT c.channel, c.ga, e.ts AS last_ts, e.value AS last_value
  FROM channels c
  LEFT JOIN LATERAL (
    SELECT e.ts, e.value FROM events e
    WHERE e.house_id = 'house' AND e.device_id = 'lm-main'
      AND e.ga = c.ga AND e.type IN ('knx.groupwrite', 'knx.groupresponse')
      AND e.ts <= now()
      AND CASE WHEN jsonb_typeof(e.value) = 'number'
               THEN (e.value #>> '{}')::numeric >= 0 ELSE false END
    ORDER BY e.ts DESC, e.id DESC LIMIT 1
  ) e ON true
)
SELECT channel, ga, last_ts, last_value,
       (last_ts IS NULL OR last_ts < now() - interval '10 minutes') AS is_stale
FROM latest
