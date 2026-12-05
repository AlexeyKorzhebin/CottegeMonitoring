-- Minimal durable inputs for exact monthly rebuilds after raw retention.
-- Explicit event edits/deletes are mirrored, but Timescale drop_chunks does not
-- issue row DELETE triggers. No copy of raw_json or unrelated telemetry.
CREATE TABLE IF NOT EXISTS public.energy_monthly_source_rows (
    id bigint NOT NULL, ts timestamptz NOT NULL, house_id text NOT NULL,
    ga text NOT NULL, type text, value jsonb, deleted boolean NOT NULL DEFAULT false,
    PRIMARY KEY (id, ts)
);
CREATE INDEX IF NOT EXISTS energy_monthly_samples_house_ga_ts
    ON public.energy_monthly_source_rows(house_id, ga, ts);
CREATE OR REPLACE VIEW public.energy_monthly_samples AS
SELECT id, ts, house_id, ga, type, value FROM public.energy_monthly_source_rows
WHERE NOT deleted;
