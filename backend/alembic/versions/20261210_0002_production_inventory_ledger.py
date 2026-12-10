"""Track actual production inventory usage and token revocation.

Revision ID: 20261210_0002
Revises: 20261210_0001
"""

from alembic import op
import sqlalchemy as sa

revision = "20261210_0002"
down_revision = "20261210_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "stock_consumptions",
        sa.Column("quantity_required", sa.Float(), server_default="0", nullable=False),
    )
    op.add_column(
        "stock_consumptions",
        sa.Column("quantity_shortage", sa.Float(), server_default="0", nullable=False),
    )
    op.add_column(
        "stock_consumptions",
        sa.Column("usage_source", sa.String(length=30), server_default="estimated", nullable=False),
    )
    op.execute("UPDATE stock_consumptions SET quantity_required = quantity_allocated")
    op.execute(
        "UPDATE stock_consumptions "
        "SET quantity_used = CASE "
        "WHEN quantity_wasted >= quantity_allocated THEN 0 "
        "ELSE quantity_allocated - quantity_wasted END "
        "WHERE quantity_wasted > 0 AND quantity_used = quantity_allocated"
    )
    op.add_column(
        "service_reconciliations",
        sa.Column("details", sa.Text(), server_default="{}", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
    op.drop_column("service_reconciliations", "details")
    op.drop_column("stock_consumptions", "usage_source")
    op.drop_column("stock_consumptions", "quantity_shortage")
    op.drop_column("stock_consumptions", "quantity_required")
