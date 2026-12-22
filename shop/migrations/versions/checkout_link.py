"""Remember which purchase prompted a top-up, including across restarts."""

import sqlalchemy as sa
from alembic import op

revision = "checkout_link"
down_revision = "ton"


def upgrade():
    op.add_column("rocket_invoices", sa.Column("checkout_id", sa.BigInteger()))


def downgrade():
    op.drop_column("rocket_invoices", "checkout_id")
