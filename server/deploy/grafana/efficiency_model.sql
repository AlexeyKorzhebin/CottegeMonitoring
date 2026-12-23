-- Installed as cottage by deploy_efficiency.sh. No changes to raw telemetry.
CREATE TABLE IF NOT EXISTS public.energy_efficiency_models (
    trained_on date PRIMARY KEY,
    samples integer NOT NULL, first_day date NOT NULL, last_day date NOT NULL,
    intercept float8 NOT NULL, slope float8 NOT NULL, low_c integer NOT NULL,
    high_c integer NOT NULL, mae float8 NOT NULL
);
GRANT SELECT ON public.energy_efficiency_models TO cottage_grafana;
-- Initial model from the original study, kept if validation rejects a new fit.
INSERT INTO public.energy_efficiency_models VALUES
    ('2026-12-22',26,'2026-11-01','2026-12-22',75.7062639,-3.84920627,-9,5,5.071)
ON CONFLICT DO NOTHING;

CREATE OR REPLACE PROCEDURE public.energy_efficiency_fit_job(job_id integer, config jsonb)
LANGUAGE plpgsql SET search_path = public, pg_temp AS $proc$
DECLARE
    today_msk date := (now() AT TIME ZONE 'Europe/Moscow')::date;
    from_at timestamptz := greatest(today_msk-120,date '2026-11-01')::timestamp AT TIME ZONE 'Europe/Moscow';
    to_at timestamptz := today_msk::timestamp AT TIME ZONE 'Europe/Moscow';
BEGIN
    INSERT INTO public.energy_efficiency_models
    SELECT today_msk, candidate.* FROM (
__TRAIN__
    ) candidate
    ON CONFLICT (trained_on) DO UPDATE SET
        samples=excluded.samples,first_day=excluded.first_day,last_day=excluded.last_day,
        intercept=excluded.intercept,slope=excluded.slope,low_c=excluded.low_c,
        high_c=excluded.high_c,mae=excluded.mae;
END
$proc$;

SELECT public.add_job('public.energy_efficiency_fit_job', interval '1 day',
    initial_start => ((now() AT TIME ZONE 'Europe/Moscow')::date+1+time '03:20') AT TIME ZONE 'Europe/Moscow',
    fixed_schedule => true)
WHERE NOT EXISTS (SELECT 1 FROM timescaledb_information.jobs
                  WHERE proc_schema='public' AND proc_name='energy_efficiency_fit_job');

-- Keep the actual source timestamps of the periodic KNX snapshots. current_state
-- otherwise overwrites them. No synthetic measurements are inserted into events.
CREATE TABLE IF NOT EXISTS public.energy_floor_samples (
    ts timestamptz NOT NULL, ga text NOT NULL, active boolean NOT NULL,
    PRIMARY KEY (ts,ga)
);
GRANT SELECT ON public.energy_floor_samples TO cottage_grafana;
CREATE OR REPLACE PROCEDURE public.energy_floor_sample_job(job_id integer, config jsonb)
LANGUAGE sql SET search_path = public, pg_temp AS $proc$
    INSERT INTO public.energy_floor_samples(ts,ga,active)
    SELECT ts, replace(ga,'-','/'), value='true'::jsonb
    FROM public.current_state
    WHERE house_id='house' AND ga LIKE '1-4-%' AND value IN ('true'::jsonb,'false'::jsonb)
      AND ts BETWEEN now()-interval '5 minutes' AND now()
    ON CONFLICT DO NOTHING;
$proc$;

SELECT public.add_job('public.energy_floor_sample_job', interval '1 minute',
                      initial_start => now() + interval '3 seconds')
WHERE NOT EXISTS (SELECT 1 FROM timescaledb_information.jobs
                  WHERE proc_schema='public' AND proc_name='energy_floor_sample_job');
