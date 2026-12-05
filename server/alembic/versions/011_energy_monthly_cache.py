"""Cache exact closed-month electricity totals with event invalidation."""

from pathlib import Path

from alembic import op

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source = Path(__file__).resolve().parents[1] / "sql"
    # These SQL sources ship inside the existing /app/alembic Docker directory.
    async def install(connection):
        raw = await connection.get_raw_connection()
        await raw.driver_connection.execute("SET LOCAL lock_timeout = '5s'")
        for name in ("energy_monthly_samples.sql", "energy_monthly_uncached.sql",
                     "energy_monthly_cache.sql"):
            await raw.driver_connection.execute((source / name).read_text())

    op.run_async(install)


def downgrade() -> None:
    # Retain history and maintenance through application rollback. Disabling the
    # mirror would lose explicit edits/deletes before a subsequent re-upgrade.
    pass
