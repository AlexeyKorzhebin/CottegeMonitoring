__DAILY__, model AS (
    SELECT intercept, slope, low_c, high_c, samples, mae, to_char(trained_on, 'DD.MM.YYYY') AS fit_date
    FROM public.energy_efficiency_models ORDER BY trained_on DESC LIMIT 1
), estimates AS (
    SELECT *, CASE WHEN outside BETWEEN low_c AND high_c
                   THEN (intercept + slope * outside)::numeric * fraction END AS forecast,
           first_value(prior_kwh) OVER (PARTITION BY month ORDER BY day) AS before_period
    FROM daily CROSS JOIN model
), charges AS (
    SELECT *, before_period + sum(forecast) OVER (PARTITION BY month ORDER BY day) AS after_estimate
    FROM estimates
), result AS (
    SELECT *, (__AFTER__) - (__BEFORE__) AS forecast_rub,
           fraction >= 0.99998 AND day_kwh > forecast + greatest(15,forecast*0.15) AS excess
    FROM charges
)
SELECT to_char(day,'DD.MM.YYYY') AS label, day_kwh, day_source, outside, inside, fraction,
       low_c, high_c, samples, fit_date, mae, slope, intercept, forecast, excess, CASE WHEN heating BETWEEN 0 AND day_kwh THEN heating END AS heat,
       CASE WHEN count(day_kwh) OVER () = count(*) OVER () THEN sum(day_kwh) OVER () END AS actual_total,
       CASE WHEN count(forecast) OVER () = count(*) OVER () THEN sum(forecast) OVER () END AS normal_total,
       CASE WHEN count(forecast-day_kwh) OVER () = count(*) OVER () THEN sum(forecast-day_kwh) OVER () END AS saved,
       CASE WHEN count(forecast_rub-day_rub) OVER () = count(*) OVER () THEN sum(forecast_rub-day_rub) OVER () END AS saved_rub
FROM result ORDER BY day
