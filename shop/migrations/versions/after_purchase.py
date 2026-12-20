"""Optional per-product message for a successful purchase."""

import sqlalchemy as sa
from alembic import op

revision = "after_purchase"
down_revision = "reward_sources"


def upgrade():
    op.add_column(
        "products",
        sa.Column("after_purchase", sa.String(), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_column("products", "after_purchase")
