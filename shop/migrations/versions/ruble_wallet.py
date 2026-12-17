"""Preserve old simulation data and add RUB settlement metadata."""

import sqlalchemy as sa
from alembic import op

revision = "ruble_wallet"
down_revision = "rocket"


def upgrade():
    op.add_column("users", sa.Column("legacy_demo", sa.JSON()))
    for key, kind in [
        ("rubles", sa.BigInteger()),
        ("fee_rub", sa.BigInteger()),
        ("rate", sa.String()),
        ("credited_at", sa.DateTime()),
    ]:
        op.add_column("rocket_invoices", sa.Column(key, kind))
    for key, kind in [
        ("reference", sa.String()),
        ("provider_id", sa.String()),
        ("rate", sa.String()),
        ("cents", sa.BigInteger()),
        ("testnet", sa.Boolean()),
        ("checked_at", sa.DateTime()),
    ]:
        op.add_column("payments", sa.Column(key, kind))
    op.create_index("uq_payout_reference", "payments", ["reference"], unique=True)
    op.create_index(
        "uq_payout_remote", "payments", ["testnet", "provider_id"], unique=True
    )


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup to avoid losing monetary records.")
