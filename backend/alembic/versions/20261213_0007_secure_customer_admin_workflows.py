"""Add communication preferences, password recovery, and administrator MFA.

Revision ID: 20261213_0007
Revises: 20261212_0006
"""

from alembic import op
import sqlalchemy as sa


revision = "20261213_0007"
down_revision = "20261212_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customer_profiles") as batch:
        batch.add_column(
            sa.Column("order_email_notifications", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch.add_column(
            sa.Column("order_sms_notifications", sa.Boolean(), nullable=False, server_default=sa.true())
        )

    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("mfa_secret_encrypted", sa.String(length=512), nullable=True))
        batch.add_column(sa.Column("mfa_pending_secret_encrypted", sa.String(length=512), nullable=True))
        batch.add_column(sa.Column("mfa_pending_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("mfa_last_totp_counter", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("mfa_recovery_codes", sa.String(length=4000), nullable=False, server_default="[]"))

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])
    op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"], unique=True)

    op.create_table(
        "admin_mfa_challenges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_admin_mfa_challenges_user_id", "admin_mfa_challenges", ["user_id"])
    op.create_index("ix_admin_mfa_challenges_token_hash", "admin_mfa_challenges", ["token_hash"], unique=True)


def downgrade() -> None:
    raise RuntimeError("Downgrade is disabled to preserve account-security and notification-preference data.")
