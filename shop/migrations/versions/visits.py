"""Keep daily activity history for period reports."""

import sqlalchemy as sa
from alembic import op

revision = "activity"
down_revision = "b5cbcbcdfb36"


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.add_column(
            "users", sa.Column("visits", sa.JSON(), nullable=False, server_default="[]")
        )
        op.execute("UPDATE users SET visits=json_array(date(seen))")
        return
    op.add_column("users", sa.Column("visits", sa.JSON()))
    op.execute("UPDATE users SET visits=json_build_array(to_char(seen,'YYYY-MM-DD'))")
    op.alter_column("users", "visits", nullable=False)


def downgrade():
    op.drop_column("users", "visits")
