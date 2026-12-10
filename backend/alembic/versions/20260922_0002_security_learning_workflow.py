"""Synchronize security, learning, and production-accounting schema.

Revision ID: 20260922_0002
Revises: 20260922_0001
"""

from alembic import op
import sqlalchemy as sa

revision = "20260922_0002"
down_revision = "20260922_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mobile_number", sa.String(length=30), nullable=True))
    op.add_column("users", sa.Column("otp_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("otp_code", sa.String(length=12), nullable=True))
    op.add_column("users", sa.Column("otp_expires_at", sa.DateTime(), nullable=True))
    op.add_column("users", sa.Column("otp_hash", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("otp_sent_at", sa.DateTime(), nullable=True))
    op.add_column("users", sa.Column("otp_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_users_mobile_number", "users", ["mobile_number"], unique=True)
    op.create_table("otp_challenges", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("mobile_number", sa.String(length=30), nullable=False), sa.Column("otp_hash", sa.String(length=255), nullable=False), sa.Column("expires_at", sa.DateTime(), nullable=False), sa.Column("sent_at", sa.DateTime(), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"), sa.Column("consumed_at", sa.DateTime(), nullable=True), sa.UniqueConstraint("mobile_number"))
    op.create_index("ix_otp_challenges_mobile_number", "otp_challenges", ["mobile_number"], unique=False)
    op.create_table("auth_throttles", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("key", sa.String(length=255), nullable=False), sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"), sa.Column("window_started_at", sa.DateTime(), nullable=False), sa.Column("blocked_until", sa.DateTime(), nullable=True), sa.UniqueConstraint("key"))
    op.create_index("ix_auth_throttles_key", "auth_throttles", ["key"], unique=False)
    op.create_table("forecast_results", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("ingredient_id", sa.Integer(), sa.ForeignKey("ingredients.id"), nullable=True), sa.Column("dish_id", sa.Integer(), sa.ForeignKey("dishes.id"), nullable=True), sa.Column("period", sa.String(length=50), nullable=False), sa.Column("prediction_type", sa.String(length=50), nullable=False), sa.Column("predicted_value", sa.Float(), nullable=False), sa.Column("suggested_purchase_qty", sa.Float(), nullable=False), sa.Column("actual_value", sa.Float(), nullable=True), sa.Column("model_name", sa.String(length=100), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table("model_update_logs", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("model_name", sa.String(length=100), nullable=False), sa.Column("model_family", sa.String(length=50), nullable=False), sa.Column("update_type", sa.String(length=50), nullable=False), sa.Column("metric_name", sa.String(length=50), nullable=False), sa.Column("metric_value", sa.Float(), nullable=False), sa.Column("status", sa.String(length=50), nullable=False), sa.Column("details", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table("learning_observations", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("model_name", sa.String(length=100), nullable=False), sa.Column("model_family", sa.String(length=50), nullable=False), sa.Column("observation_type", sa.String(length=50), nullable=False), sa.Column("ingredient_id", sa.Integer(), sa.ForeignKey("ingredients.id"), nullable=True), sa.Column("dish_id", sa.Integer(), sa.ForeignKey("dishes.id"), nullable=True), sa.Column("predicted_value", sa.Float(), nullable=False), sa.Column("actual_value", sa.Float(), nullable=False), sa.Column("error", sa.Float(), nullable=False), sa.Column("details", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table("ingredient_learning_signals", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("yield_entry_id", sa.Integer(), sa.ForeignKey("yield_entries.id"), nullable=False), sa.Column("ingredient_id", sa.Integer(), sa.ForeignKey("ingredients.id"), nullable=False), sa.Column("predicted_waste_quantity", sa.Float(), nullable=False), sa.Column("actual_waste_quantity", sa.Float(), nullable=False), sa.Column("difference", sa.Float(), nullable=False), sa.Column("source_text", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.add_column("daily_menus", sa.Column("cutoff_at", sa.DateTime(), nullable=True))
    op.add_column("production_batches", sa.Column("sop_snapshot", sa.Text(), nullable=False, server_default="{}"))
    op.add_column("stock_consumptions", sa.Column("quantity_returned", sa.Float(), nullable=False, server_default="0"))
    op.add_column("stock_consumptions", sa.Column("quantity_wasted", sa.Float(), nullable=False, server_default="0"))
    with op.batch_alter_table("service_reconciliations") as batch_op:
        batch_op.create_unique_constraint("uq_service_reconciliation_daily_menu", ["daily_menu_id"])
    with op.batch_alter_table("yield_entries") as batch_op:
        batch_op.create_unique_constraint("uq_yield_entry_per_batch", ["production_batch_id"])
    with op.batch_alter_table("waste_decompositions") as batch_op:
        batch_op.create_unique_constraint("uq_waste_per_yield_ingredient", ["yield_entry_id", "ingredient_id"])
    with op.batch_alter_table("stock_consumptions") as batch_op:
        batch_op.create_unique_constraint("uq_stock_consumption_batch_ingredient", ["production_batch_id", "ingredient_id"])


def downgrade() -> None:
    # Deliberately preserve operational history on downgrade.
    raise RuntimeError("Downgrading this operational-data migration is not supported.")
