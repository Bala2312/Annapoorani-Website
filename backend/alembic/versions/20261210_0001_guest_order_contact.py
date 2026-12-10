"""Allow guest orders and persist customer contact details.

Revision ID: 20261210_0001
Revises: 8964617481b7
"""

from alembic import op
import sqlalchemy as sa

revision = "20261210_0001"
down_revision = "8964617481b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("orders", "user_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("orders", sa.Column("customer_phone", sa.String(length=30), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Downgrading guest-order support is not supported.")
