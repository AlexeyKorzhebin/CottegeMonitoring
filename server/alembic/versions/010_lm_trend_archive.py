"""Adopt independently archived LM aggregates without changing event history."""

from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF NOT EXISTS adopts the tables created by the scoped recovery operation.
    op.execute("""
        CREATE TABLE IF NOT EXISTS public.lm_trend_archive_sources (
            sha256 text PRIMARY KEY,
            source text NOT NULL,
            imported_at timestamptz NOT NULL DEFAULT now(),
            payload jsonb NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS public.lm_trend_archive_samples (
            house_id text NOT NULL,
            trend_id integer NOT NULL,
            ga text NOT NULL,
            object_id integer NOT NULL,
            bucket_start timestamptz NOT NULL,
            bucket_end timestamptz NOT NULL,
            aggregation text NOT NULL,
            value double precision NOT NULL,
            units text,
            resolution_seconds integer NOT NULL,
            source_sha256 text NOT NULL
                REFERENCES public.lm_trend_archive_sources(sha256),
            raw_sample jsonb NOT NULL,
            PRIMARY KEY (house_id, trend_id, bucket_start, bucket_end),
            CHECK (bucket_end > bucket_start)
        )
    """)
    # Fresh installs may provision Grafana later; its deploy.sh grants all tables.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'cottage_grafana') THEN
                -- Adopt recovery tables already owned/granted by postgres
                -- without demanding grant authority from the app role.
                IF NOT has_table_privilege('cottage_grafana',
                        'public.lm_trend_archive_sources', 'SELECT') OR
                   NOT has_table_privilege('cottage_grafana',
                        'public.lm_trend_archive_samples', 'SELECT') THEN
                    GRANT SELECT ON public.lm_trend_archive_sources,
                        public.lm_trend_archive_samples TO cottage_grafana;
                END IF;
            END IF;
        END $$
    """)


def downgrade() -> None:
    # Retain independently recovered user telemetry even when code is rolled back.
    pass
