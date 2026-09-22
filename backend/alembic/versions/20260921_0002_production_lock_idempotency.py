"""Add idempotent production batch uniqueness and order lock metadata.

Revision ID: 20260921_0002
Revises: 20260921_0001
Create Date: 2026-09-21
"""

from alembic import op

revision = "20260921_0002"
down_revision = "20260921_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_production_batch_service_dish",
        "production_batches",
        ["daily_menu_id", "dish_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_production_batch_service_dish", "production_batches", type_="unique")
