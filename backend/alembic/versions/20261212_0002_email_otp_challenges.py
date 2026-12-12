"""Add email OTP challenge storage.

Revision ID: 20261212_0002
Revises: 20261212_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0002"
down_revision = "20261212_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_otp_challenges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("otp_hash", sa.String(length=255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_email_otp_challenges_email", "email_otp_challenges", ["email"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_email_otp_challenges_email", table_name="email_otp_challenges")
    op.drop_table("email_otp_challenges")
