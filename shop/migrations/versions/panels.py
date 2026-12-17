"""Last menu per private chat, independent of temporary form state."""

import sqlalchemy as sa
from alembic import op

revision = "panels"
down_revision = "invoice_fees"


def upgrade():
    op.add_column(
        "users", sa.Column("panels", sa.JSON(), nullable=False, server_default="{}")
    )


def downgrade():
    op.drop_column("users", "panels")
