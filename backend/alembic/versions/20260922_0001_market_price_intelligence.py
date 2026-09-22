"""Add richer market price metadata for cost intelligence.

Revision ID: 20260922_0001
Revises: 20260921_0003
Create Date: 2026-09-22
"""

from alembic import op
import sqlalchemy as sa

revision = "20260922_0001"
down_revision = "20260921_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("market_prices", sa.Column("market", sa.String(length=100), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("commodity", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("unit", sa.String(length=50), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("source", sa.String(length=150), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("status", sa.String(length=50), nullable=False, server_default="available"))
    op.add_column("market_prices", sa.Column("minimum_price", sa.Float(), nullable=True))
    op.add_column("market_prices", sa.Column("maximum_price", sa.Float(), nullable=True))
    op.add_column("market_prices", sa.Column("modal_price", sa.Float(), nullable=True))
    op.add_column("market_prices", sa.Column("modality", sa.String(length=50), nullable=False, server_default="market"))
    op.add_column("market_prices", sa.Column("retrieval_timestamp", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("market_prices", "retrieval_timestamp")
    op.drop_column("market_prices", "modality")
    op.drop_column("market_prices", "modal_price")
    op.drop_column("market_prices", "maximum_price")
    op.drop_column("market_prices", "minimum_price")
    op.drop_column("market_prices", "status")
    op.drop_column("market_prices", "source")
    op.drop_column("market_prices", "unit")
    op.drop_column("market_prices", "commodity")
    op.drop_column("market_prices", "market")
