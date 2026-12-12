"""Add customer profiles, addresses, refund requests, and confirmation timestamps.

Revision ID: 20261212_0004
Revises: 20261212_0003
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0004"
down_revision = "20261212_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("sex", sa.String(length=30), nullable=False, server_default=""),
        sa.Column("favorite_dishes", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("dietary_preferences", sa.Text(), nullable=False, server_default=""),
        sa.Column("allergy_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("communication_preferences", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_customer_profile_user"),
    )
    op.create_index("ix_customer_profiles_user_id", "customer_profiles", ["user_id"], unique=True)

    op.create_table(
        "customer_addresses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("customer_profiles.id"), nullable=False),
        sa.Column("label", sa.String(length=50), nullable=False, server_default="Home"),
        sa.Column("house_flat", sa.String(length=150), nullable=False),
        sa.Column("street", sa.String(length=255), nullable=False),
        sa.Column("area", sa.String(length=150), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("pin_code", sa.String(length=20), nullable=False),
        sa.Column("landmark", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("delivery_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_customer_addresses_user_id", "customer_addresses", ["user_id"], unique=False)
    op.create_index("ix_customer_addresses_profile_id", "customer_addresses", ["profile_id"], unique=False)

    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("refund_reason", sa.Text(), nullable=True))
        batch.add_column(sa.Column("refund_requested_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("confirmed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Downgrade is disabled to preserve customer profiles and refund history.")
