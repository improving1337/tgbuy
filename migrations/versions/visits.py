"""Keep daily activity history for period reports."""

from alembic import op
import sqlalchemy as sa

revision = "activity"
down_revision = "b5cbcbcdfb36"


def upgrade():
    op.add_column("users", sa.Column("visits", sa.JSON()))
    op.execute("UPDATE users SET visits=json_build_array(to_char(seen,'YYYY-MM-DD'))")
    op.alter_column("users", "visits", nullable=False)


def downgrade():
    op.drop_column("users", "visits")
