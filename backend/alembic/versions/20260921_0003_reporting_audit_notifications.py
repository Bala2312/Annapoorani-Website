"""Add daily summary, notifications, and reporting audit schema.

Revision ID: 20260921_0003
Revises: 20260921_0002
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa

revision = "20260921_0003"
down_revision = "20260921_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_summaries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("total_orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_order_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("orders_by_service", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("dishes_ordered", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("planned_production", sa.Float(), nullable=False, server_default="0"),
        sa.Column("actual_production", sa.Float(), nullable=False, server_default="0"),
        sa.Column("yield_variance", sa.Float(), nullable=False, server_default="0"),
        sa.Column("ingredient_consumption", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("waste_quantities", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("shortages", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("allocation_totals", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("service_reconciliation_status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("fulfilled_orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cancelled_orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unresolved_discrepancies", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("ready", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("generated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_daily_summaries_business_date"), "daily_summaries", ["business_date"], unique=True)
    op.create_index(op.f("ix_daily_summaries_id"), "daily_summaries", ["id"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=50), nullable=False, server_default="info"),
        sa.Column("title", sa.String(length=150), nullable=False, server_default=""),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("entity_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_notifications_id"), "notifications", ["id"], unique=False)
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=150), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_logs_id"), "audit_logs", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_logs_id"), table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index(op.f("ix_notifications_user_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_id"), table_name="notifications")
    op.drop_table("notifications")
    op.drop_index(op.f("ix_daily_summaries_id"), table_name="daily_summaries")
    op.drop_index(op.f("ix_daily_summaries_business_date"), table_name="daily_summaries")
    op.drop_table("daily_summaries")
