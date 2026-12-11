"""Add customer-facing dish photo path.

Revision ID: 20261211_0001
Revises: 20261210_0002
"""

from alembic import op
import sqlalchemy as sa

revision = "20261211_0001"
down_revision = "20261210_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dishes", sa.Column("image_url", sa.String(length=255), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("dishes", "image_url")
