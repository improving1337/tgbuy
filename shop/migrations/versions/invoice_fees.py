"""NULL keeps the original provider request for invoices issued before this upgrade."""

import sqlalchemy as sa
from alembic import op

revision = "invoice_fees"
down_revision = "bank_response"


def upgrade():
    op.add_column(
        "rocket_invoices", sa.Column("fee_kopecks", sa.BigInteger(), nullable=True)
    )


def downgrade():
    raise RuntimeError("Restore a backup to preserve the original invoice amounts.")
