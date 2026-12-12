"""Add persistent business settings, policies, and order payment/delivery fields.

Revision ID: 20261212_0003
Revises: 20261212_0002
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0003"
down_revision = "20261212_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "business_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key", name="uq_business_setting_key"),
    )
    op.create_index("ix_business_settings_key", "business_settings", ["key"], unique=True)

    op.create_table(
        "policy_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("content_type", sa.String(length=30), nullable=False, server_default="text"),
        sa.Column("text_content", sa.Text(), nullable=False, server_default=""),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("file_path", sa.String(length=500), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("slug", name="uq_policy_slug"),
    )
    op.create_index("ix_policy_documents_slug", "policy_documents", ["slug"], unique=True)
    op.create_index("ix_policy_documents_id", "policy_documents", ["id"], unique=False)

    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("delivery_address", sa.Text(), nullable=True))
        batch.add_column(sa.Column("delivery_fee", sa.Numeric(10, 2), nullable=False, server_default="0"))
        batch.add_column(sa.Column("payment_status", sa.String(length=50), nullable=False, server_default="unpaid"))
        batch.add_column(sa.Column("payment_provider", sa.String(length=50), nullable=False, server_default="manual"))
        batch.add_column(sa.Column("payment_reference", sa.String(length=150), nullable=True))
        batch.add_column(sa.Column("refund_status", sa.String(length=50), nullable=False, server_default="none"))
        batch.add_column(sa.Column("refund_amount", sa.Numeric(10, 2), nullable=False, server_default="0"))
        batch.add_column(sa.Column("confirmation_status", sa.String(length=50), nullable=False, server_default="pending"))
        batch.add_column(sa.Column("cancelled_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("cancellation_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Downgrade is disabled to preserve order and policy history.")
