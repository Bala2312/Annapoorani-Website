"""WhatsApp ordering bot: order source and conversation state.

Revision ID: 20261228_0011
Revises: 20261218_0010
"""

from alembic import op
import sqlalchemy as sa


revision = "20261228_0011"
down_revision = "20261218_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("source", sa.String(length=20), nullable=False, server_default="website"),
    )
    op.create_table(
        "whatsapp_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("wa_id", sa.String(length=32), nullable=False),
        sa.Column("profile_name", sa.String(length=150), nullable=False, server_default=""),
        sa.Column("state", sa.String(length=30), nullable=False, server_default="idle"),
        sa.Column("daily_menu_id", sa.Integer(), nullable=True),
        sa.Column("cart", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("door_number", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("note", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("last_order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("waitlisted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_whatsapp_sessions_wa_id", "whatsapp_sessions", ["wa_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_whatsapp_sessions_wa_id", table_name="whatsapp_sessions")
    op.drop_table("whatsapp_sessions")
    op.drop_column("orders", "source")
