-- Cache only closed Moscow months. Source events and the daily/hourly views
-- remain untouched. This script is deliberately safe to reinstall.
CREATE TABLE IF NOT EXISTS public.energy_monthly_cache (
    house_id text NOT NULL,
    month date NOT NULL,
    month_kwh numeric, month_rub numeric, average_rate numeric,
    tier1_rub numeric, tier2_rub numeric, tier3_rub numeric, status text,
    refreshed_at timestamptz,
    dirty boolean NOT NULL DEFAULT true,
    PRIMARY KEY (house_id, month)
);

CREATE OR REPLACE FUNCTION public.energy_monthly_mark_dirty(p_house text, p_ts timestamptz)
RETURNS void LANGUAGE sql SET search_path = public, pg_temp AS $$
    -- A reading before midnight seeds the following month; daily reports just
    -- after midnight describe the preceding day. Invalidate both dependencies.
    INSERT INTO public.energy_monthly_cache(house_id, month, dirty)
    SELECT p_house, m::date, true
    FROM generate_series(
        date_trunc('month', (p_ts - interval '15 minutes') AT TIME ZONE 'Europe/Moscow'),
        date_trunc('month', (p_ts + interval '2 hours') AT TIME ZONE 'Europe/Moscow'),
        interval '1 month') m
    WHERE p_house IS NOT NULL AND p_ts IS NOT NULL
    ON CONFLICT (house_id, month) DO UPDATE SET dirty = true
    WHERE NOT energy_monthly_cache.dirty;
$$;

CREATE OR REPLACE FUNCTION public.energy_monthly_events_dirty()
RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        IF OLD.ga IN ('32/1/59', '32/1/58') THEN
            INSERT INTO public.energy_monthly_source_rows(id, ts, house_id, ga, type, value, deleted)
            VALUES (OLD.id, OLD.ts, OLD.house_id, OLD.ga, OLD.type, OLD.value, true)
            ON CONFLICT (id, ts) DO UPDATE SET deleted = true;
            PERFORM public.energy_monthly_mark_dirty(OLD.house_id, OLD.ts);
        END IF;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        IF NEW.ga IN ('32/1/59', '32/1/58') THEN
            INSERT INTO public.energy_monthly_source_rows(id, ts, house_id, ga, type, value)
            VALUES (NEW.id, NEW.ts, NEW.house_id, NEW.ga, NEW.type, NEW.value)
            ON CONFLICT (id, ts) DO UPDATE SET house_id = EXCLUDED.house_id,
                ga = EXCLUDED.ga, type = EXCLUDED.type, value = EXCLUDED.value, deleted = false;
            PERFORM public.energy_monthly_mark_dirty(NEW.house_id, NEW.ts);
        END IF;
    END IF;
    RETURN NULL;
END;
$$;
DROP TRIGGER IF EXISTS energy_monthly_events_dirty ON public.events;
CREATE TRIGGER energy_monthly_events_dirty
AFTER INSERT OR UPDATE OR DELETE ON public.events
FOR EACH ROW EXECUTE FUNCTION public.energy_monthly_events_dirty();

CREATE OR REPLACE FUNCTION public.energy_monthly_refresh()
RETURNS void LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    target record;
    result record;
    current_month date := date_trunc('month', now() AT TIME ZONE 'Europe/Moscow')::date;
BEGIN
    -- One worker only. Holding each dirty row lock through recomputation means
    -- a concurrent event transaction re-dirties the row after our commit.
    IF NOT pg_try_advisory_xact_lock(714032659) THEN RETURN; END IF;
    FOR target IN
        SELECT c.house_id, c.month FROM public.energy_monthly_cache c
        WHERE c.month < current_month AND c.dirty
        ORDER BY c.house_id, c.month FOR UPDATE
    LOOP
        SELECT * INTO result FROM public.energy_monthly_uncached(
            target.month::timestamp AT TIME ZONE 'Europe/Moscow',
            (target.month + interval '1 month') AT TIME ZONE 'Europe/Moscow',
            target.house_id);
        UPDATE public.energy_monthly_cache SET
            month_kwh = result.month_kwh, month_rub = result.month_rub,
            average_rate = result.average_rate, tier1_rub = result.tier1_rub,
            tier2_rub = result.tier2_rub, tier3_rub = result.tier3_rub,
            status = result.status, refreshed_at = now(), dirty = false
        WHERE house_id = target.house_id AND month = target.month;
    END LOOP;
END;
$$;

CREATE TABLE IF NOT EXISTS public.energy_monthly_cache_setup (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    backfilled_at timestamptz
);
INSERT INTO public.energy_monthly_cache_setup(singleton) VALUES (true) ON CONFLICT DO NOTHING;

CREATE OR REPLACE PROCEDURE public.energy_monthly_sync()
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    -- A persisted marker makes fresh installs self-initializing and retries safe.
    PERFORM 1 FROM public.energy_monthly_cache_setup WHERE singleton FOR UPDATE;
    IF EXISTS (SELECT FROM public.energy_monthly_cache_setup WHERE backfilled_at IS NULL) THEN
        INSERT INTO public.energy_monthly_source_rows(id, ts, house_id, ga, type, value)
        SELECT id, ts, house_id, ga, type, value FROM public.events
        WHERE ga IN ('32/1/59', '32/1/58') ON CONFLICT (id, ts) DO NOTHING;
        INSERT INTO public.energy_monthly_cache(house_id, month)
        SELECT house_id, date_trunc('month', min(ts) AT TIME ZONE 'Europe/Moscow')::date
        FROM public.energy_monthly_samples GROUP BY house_id
        ON CONFLICT DO NOTHING;
        UPDATE public.energy_monthly_cache_setup SET backfilled_at = now();
    END IF;
    -- Also close empty calendar months when a meter stays offline.
    INSERT INTO public.energy_monthly_cache(house_id, month)
    SELECT first.house_id, m::date FROM (
        SELECT house_id, min(month) AS first_month
        FROM public.energy_monthly_cache GROUP BY house_id
    ) first CROSS JOIN LATERAL generate_series(first.first_month::timestamp,
        date_trunc('month', now() AT TIME ZONE 'Europe/Moscow') - interval '1 month',
        interval '1 month') m
    ON CONFLICT DO NOTHING;
    PERFORM public.energy_monthly_refresh();
END $$;

CREATE OR REPLACE FUNCTION public.energy_monthly_cached(
    start_at timestamptz, stop_at timestamptz, p_house_id text DEFAULT 'house')
RETURNS TABLE(month date, "time" timestamptz, month_kwh numeric, month_rub numeric,
              average_rate numeric, tier1_rub numeric, tier2_rub numeric,
              tier3_rub numeric, status text)
LANGUAGE sql STABLE SET search_path = public, pg_temp AS $$
    WITH months AS (
        SELECT m::date AS month FROM generate_series(
            date_trunc('month', start_at AT TIME ZONE 'Europe/Moscow'),
            LEAST(date_trunc('month', (stop_at - interval '1 microsecond') AT TIME ZONE 'Europe/Moscow'),
                  date_trunc('month', now() AT TIME ZONE 'Europe/Moscow')),
            interval '1 month') m WHERE stop_at > start_at AND start_at < now()
    )
    SELECT m.month, m.month::timestamp AT TIME ZONE 'Europe/Moscow', c.month_kwh,
           c.month_rub, c.average_rate, c.tier1_rub, c.tier2_rub, c.tier3_rub, c.status
    FROM months m JOIN public.energy_monthly_cache c USING (month)
    WHERE c.house_id = p_house_id AND NOT c.dirty AND c.refreshed_at IS NOT NULL
      AND m.month < date_trunc('month', now() AT TIME ZONE 'Europe/Moscow')::date
    UNION ALL
    SELECT fresh.* FROM months m
    LEFT JOIN public.energy_monthly_cache c ON c.month = m.month AND c.house_id = p_house_id
    CROSS JOIN LATERAL public.energy_monthly_uncached(
        m.month::timestamp AT TIME ZONE 'Europe/Moscow',
        (m.month + interval '1 month') AT TIME ZONE 'Europe/Moscow', p_house_id) fresh
    WHERE c.month IS NULL OR c.dirty OR c.refreshed_at IS NULL
       OR m.month = date_trunc('month', now() AT TIME ZONE 'Europe/Moscow')::date
    ORDER BY month;
$$;

-- Rates and calculation semantics are embedded in the canonical SQL function.
-- Invalidate previous results when this setup is reapplied.
UPDATE public.energy_monthly_cache SET dirty = true;

DO $$ BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'cottage_grafana') THEN
        GRANT SELECT ON public.energy_monthly_cache, public.energy_monthly_samples,
            public.energy_monthly_source_rows, public.energy_monthly_cache_setup TO cottage_grafana;
    END IF;
END $$;
