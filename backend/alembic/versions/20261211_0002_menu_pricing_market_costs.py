"""Persist dish presentation, customer prices, and mandi snapshots.

Revision ID: 20261211_0002
Revises: 20261211_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261211_0002"
down_revision = "20261211_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dishes", sa.Column("menu_label", sa.String(length=40), nullable=False, server_default=""))
    op.add_column("ingredients", sa.Column("market_commodity", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("daily_menu_items", sa.Column("unit_price", sa.Numeric(10, 2), nullable=True))
    op.add_column("order_items", sa.Column("unit_price", sa.Numeric(10, 2), nullable=True))
    op.add_column("stock_consumptions", sa.Column("predicted_quantity", sa.Float(), nullable=True))
    op.add_column("daily_summaries", sa.Column("cost_analysis", sa.Text(), nullable=False, server_default="{}"))

    op.create_table(
        "mandi_price_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("record_date", sa.Date(), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column("market", sa.String(length=160), nullable=False),
        sa.Column("commodity", sa.String(length=120), nullable=False),
        sa.Column("variety", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("grade", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("minimum_price_per_quintal", sa.Numeric(12, 2), nullable=False),
        sa.Column("maximum_price_per_quintal", sa.Numeric(12, 2), nullable=False),
        sa.Column("modal_price_per_quintal", sa.Numeric(12, 2), nullable=False),
        sa.Column("modal_price_per_kg", sa.Numeric(12, 4), nullable=False),
        sa.Column("source", sa.String(length=150), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "record_date",
            "state",
            "district",
            "market",
            "commodity",
            "variety",
            "grade",
            name="uq_mandi_price_record",
        ),
    )
    op.create_index("ix_mandi_price_records_record_date", "mandi_price_records", ["record_date"])
    op.create_index("ix_mandi_price_records_state", "mandi_price_records", ["state"])
    op.create_index("ix_mandi_price_records_district", "mandi_price_records", ["district"])
    op.create_index("ix_mandi_price_records_market", "mandi_price_records", ["market"])
    op.create_index("ix_mandi_price_records_commodity", "mandi_price_records", ["commodity"])

    op.create_table(
        "mandi_price_sync_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("source", sa.String(length=150), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commodity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latest_data_date", sa.Date(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mandi_price_sync_runs_status", "mandi_price_sync_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_mandi_price_sync_runs_status", table_name="mandi_price_sync_runs")
    op.drop_table("mandi_price_sync_runs")
    op.drop_index("ix_mandi_price_records_commodity", table_name="mandi_price_records")
    op.drop_index("ix_mandi_price_records_market", table_name="mandi_price_records")
    op.drop_index("ix_mandi_price_records_district", table_name="mandi_price_records")
    op.drop_index("ix_mandi_price_records_state", table_name="mandi_price_records")
    op.drop_index("ix_mandi_price_records_record_date", table_name="mandi_price_records")
    op.drop_table("mandi_price_records")
    op.drop_column("daily_summaries", "cost_analysis")
    op.drop_column("order_items", "unit_price")
    op.drop_column("stock_consumptions", "predicted_quantity")
    op.drop_column("daily_menu_items", "unit_price")
    op.drop_column("ingredients", "market_commodity")
    op.drop_column("dishes", "menu_label")
