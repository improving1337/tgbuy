"""Preserve non-sensitive Banka rejection codes."""

import sqlalchemy as sa
from alembic import op

revision = "bank_response"
down_revision = "banka"


def upgrade():
    op.add_column(
        "rocket_invoices", sa.Column("bank_error", sa.String(), nullable=True)
    )


def downgrade():
    op.drop_column("rocket_invoices", "bank_error")
