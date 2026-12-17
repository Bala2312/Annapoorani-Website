"""Add an audience (customer, staff, manager, admin, all) to policy documents.

Revision ID: 20261217_0009
Revises: 20261213_0008
"""

from alembic import op
import sqlalchemy as sa


revision = "20261217_0009"
down_revision = "20261213_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing policies keep showing on the public site: they default to "customer".
    op.add_column(
        "policy_documents",
        sa.Column("audience", sa.String(length=20), nullable=False, server_default="customer"),
    )
    op.create_check_constraint(
        "ck_policy_documents_audience",
        "policy_documents",
        "audience IN ('customer', 'staff', 'manager', 'admin', 'all')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_policy_documents_audience", "policy_documents", type_="check")
    op.drop_column("policy_documents", "audience")
