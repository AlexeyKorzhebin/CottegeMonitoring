"""Bounded committed cursors for strictly ordered durable device journals."""

import sqlalchemy as sa
from alembic import op

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "delivery_receipts",
        sa.Column("house_id", sa.String(64), primary_key=True),
        sa.Column("device_id", sa.String(64), primary_key=True),
        sa.Column("stream_id", sa.String(128), primary_key=True),
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "received_ts", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("delivery_receipts")
