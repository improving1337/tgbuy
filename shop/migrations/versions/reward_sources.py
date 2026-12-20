"""Existing referral balances and requests belong to xRocket."""

import sqlalchemy as sa
from alembic import op

revision = "reward_sources"
down_revision = "panels"


def upgrade():
    for table in ("users", "orders"):
        op.add_column(
            table,
            sa.Column("bank_ref", sa.BigInteger(), nullable=False, server_default="0"),
        )
    op.add_column("users", sa.Column("display_name", sa.String()))
    op.add_column(
        "payments",
        sa.Column("method", sa.String(), nullable=False, server_default="xrocket"),
    )
    for name in ("sealed_card", "last_four"):
        op.add_column("payments", sa.Column(name, sa.String()))


def downgrade():
    raise RuntimeError("Restore a backup to preserve withdrawal sources.")
