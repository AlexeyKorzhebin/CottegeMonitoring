"""Schedule closed-month electricity refreshes in TimescaleDB."""

from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE PROCEDURE public.energy_monthly_refresh_job(job_id integer, config jsonb)
        LANGUAGE sql AS $$ CALL public.energy_monthly_sync() $$
    """)
    op.execute("""
        SELECT public.add_job('public.energy_monthly_refresh_job', interval '5 minutes',
                              initial_start => now(), fixed_schedule => true)
    """)


def downgrade() -> None:
    op.execute("""
        SELECT public.delete_job(job_id) FROM timescaledb_information.jobs
        WHERE proc_schema = 'public' AND proc_name = 'energy_monthly_refresh_job'
    """)
    op.execute("DROP PROCEDURE public.energy_monthly_refresh_job(integer, jsonb)")
