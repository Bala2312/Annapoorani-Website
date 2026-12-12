"""Add durable order notification delivery queue.

Revision ID: 20261212_0006
Revises: 20261212_0005
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0006"
down_revision = "20261212_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_notification_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("recipient", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("html_body", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_order_notification_outbox_due",
        "order_notification_outbox",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_order_notification_outbox_order_id",
        "order_notification_outbox",
        ["order_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_order_notification_outbox_order_id", table_name="order_notification_outbox")
    op.drop_index("ix_order_notification_outbox_due", table_name="order_notification_outbox")
    op.drop_table("order_notification_outbox")
