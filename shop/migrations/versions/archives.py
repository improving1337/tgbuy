"""Allow sub-dollar invoices and attach one Telegram document to each unit."""

import sqlalchemy as sa
from alembic import op

revision = "archives"
down_revision = "ruble_wallet"


def upgrade():
    conn = op.get_bind()
    table = sa.Table("rocket_invoices", sa.MetaData(), autoload_with=conn)
    old = next(
        c
        for c in table.constraints
        if isinstance(c, sa.CheckConstraint) and "cents" in str(c.sqltext)
    )
    if conn.dialect.name == "sqlite":
        table.constraints.remove(old)
        table.append_constraint(
            sa.CheckConstraint("cents > 0", name="positive_invoice")
        )
        with op.batch_alter_table(table.name, copy_from=table, recreate="always"):
            pass
    else:
        op.drop_constraint(old.name, table.name, type_="check")
        op.create_check_constraint("positive_invoice", table.name, "cents > 0")
    op.add_column("units", sa.Column("archive", sa.JSON()))


def downgrade():
    raise RuntimeError(
        "Restore a backup to preserve uploaded file references and invoices."
    )
