"""Add secure stored contact enquiries.

Revision ID: 20261212_0001
Revises: 20261211_0002
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0001"
down_revision = "20261211_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contact_enquiries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=30), nullable=False),
        sa.Column("request_type", sa.String(length=50), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="new"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_contact_enquiries_id", "contact_enquiries", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_contact_enquiries_id", table_name="contact_enquiries")
    op.drop_table("contact_enquiries")
