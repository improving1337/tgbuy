"""Payment channel and one-shot notification deadline for new invoices."""

import sqlalchemy as sa
from alembic import op

revision = "banka"
down_revision = "archives"


def upgrade():
    op.add_column(
        "rocket_invoices",
        sa.Column("method", sa.String(), nullable=False, server_default="xrocket"),
    )
    op.add_column(
        "rocket_invoices", sa.Column("remind_at", sa.DateTime(), nullable=True)
    )


def downgrade():
    raise RuntimeError("Restore a backup to avoid treating RUB invoices as USDT.")
