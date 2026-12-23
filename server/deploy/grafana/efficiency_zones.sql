-- The controller issues a Boolean command for each floor every minute.
-- Do not infer OFF from silence or carry a missed OFF through a long gap.
WITH zones(ga, zone, watts) AS (VALUES
__ZONES__
), bounds AS NOT MATERIALIZED (
    SELECT ($__timeFrom())::timestamptz AS lo, least(($__timeTo())::timestamptz,now()) AS hi
), signals AS (
    SELECT e.ga, e.ts, e.value='true'::jsonb AS active
    FROM events e CROSS JOIN bounds b
    WHERE e.house_id='house' AND e.ga IN (SELECT ga FROM zones)
      AND e.type IN ('knx.groupwrite','knx.groupresponse') AND e.value IN ('true'::jsonb,'false'::jsonb)
      AND e.ts>=b.lo-interval '5 minutes' AND e.ts<b.hi
    UNION ALL
    SELECT s.ga,s.ts,s.active FROM public.energy_floor_samples s CROSS JOIN bounds b
    WHERE s.ga IN (SELECT ga FROM zones) AND s.ts>=b.lo-interval '5 minutes' AND s.ts<b.hi
), readings AS (
    SELECT ga,ts,CASE WHEN bool_or(active)=bool_and(active) THEN bool_or(active) END AS active
    FROM signals GROUP BY ga,ts
), segments AS (
    SELECT ga,active, greatest(0,extract(epoch FROM
            least(hi,ts+interval '5 minutes',lead(ts) OVER (PARTITION BY ga ORDER BY ts))
            - greatest(lo,ts))) AS seconds
    FROM readings CROSS JOIN bounds
), totals AS (
    SELECT ga, sum(seconds) AS known, sum(CASE WHEN active THEN seconds ELSE 0 END) AS on_seconds
    FROM segments WHERE active IS NOT NULL GROUP BY ga
)
SELECT zone AS "Зона", watts AS "Вт",
       CASE WHEN known>0 THEN round(on_seconds/3600,2) END AS "Нагрев, ч",
       CASE WHEN known>0 THEN round(watts*on_seconds/3600000,2) END AS "Учтено, кВт·ч",
       round(100*coalesce(known,0)/nullif(extract(epoch FROM hi-lo),0),1) AS "Покрытие",
       round((extract(epoch FROM hi-lo)-coalesce(known,0))/3600,2) AS "Нет данных, ч"
FROM zones CROSS JOIN bounds LEFT JOIN totals USING (ga)
WHERE hi>lo ORDER BY watts*on_seconds DESC NULLS LAST,zone
