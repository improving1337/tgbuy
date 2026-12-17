"""Isolated USDT invoice ledger."""

import sqlalchemy as sa
from alembic import op

revision = "rocket"
down_revision = "activity"


def upgrade():
    op.create_table(
        "rocket_invoices",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("date", sa.DateTime(), nullable=False),
        sa.Column("uid", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reference", sa.String(), nullable=False, unique=True),
        sa.Column("testnet", sa.Boolean(), nullable=False),
        sa.Column("cents", sa.BigInteger(), nullable=False),
        sa.Column("provider_id", sa.String()),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("link", sa.String()),
        sa.Column("paid_at", sa.DateTime()),
        sa.Column("checked_at", sa.DateTime()),
        sa.CheckConstraint("cents between 100 and 100000"),
        sa.CheckConstraint(
            "status in ('creating','active','partially_paid','paid','expired','cancelled')"
        ),
        sa.CheckConstraint(
            "status != 'paid' or (paid_at is not null and provider_id is not null)"
        ),
        sa.UniqueConstraint("testnet", "provider_id"),
    )


def downgrade():
    op.drop_table("rocket_invoices")
