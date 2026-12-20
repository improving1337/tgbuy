"""Separate TON referral funds and manual payout processing."""

import sqlalchemy as sa
from alembic import op

revision = "ton"
down_revision = "after_purchase"


def upgrade():
    for table in ("users", "orders"):
        op.add_column(
            table,
            sa.Column("ton_ref", sa.BigInteger(), nullable=False, server_default="0"),
        )
    op.add_column("payments", sa.Column("operator", sa.BigInteger()))
    op.add_column("payments", sa.Column("recipient", sa.String()))


def downgrade():
    raise RuntimeError("Restore a backup to preserve TON balances.")
