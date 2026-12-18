"""Keep admin uploads (dish photos, policy PDFs) in the database instead of R2.

Revision ID: 20261218_0010
Revises: 20261217_0009
"""

from alembic import op
import sqlalchemy as sa


revision = "20261218_0010"
down_revision = "20261217_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("key", sa.String(length=255), primary_key=True),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("stored_files")
