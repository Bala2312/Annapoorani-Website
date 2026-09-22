"""Initial schema for Cloud Kitchen core data model.

Revision ID: 20260921_0001
Revises: None
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa


revision = "20260921_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(op.f("ix_roles_id"), "roles", ["id"], unique=False)
    op.create_index(op.f("ix_roles_name"), "roles", ["name"], unique=False)

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
        sa.UniqueConstraint("email"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=False)
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)
    op.create_index(op.f("ix_users_role_id"), "users", ["role_id"], unique=False)
    op.create_index(op.f("ix_users_username"), "users", ["username"], unique=False)

    op.create_table(
        "ingredients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("unit", sa.String(length=50), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("current_stock", sa.Float(), nullable=False),
        sa.Column("reorder_threshold", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index(op.f("ix_ingredients_code"), "ingredients", ["code"], unique=False)
    op.create_index(op.f("ix_ingredients_id"), "ingredients", ["id"], unique=False)
    op.create_index(op.f("ix_ingredients_name"), "ingredients", ["name"], unique=False)

    op.create_table(
        "stock_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("quantity_received", sa.Float(), nullable=False),
        sa.Column("unit_cost", sa.Float(), nullable=False),
        sa.Column("supplier", sa.String(length=150), nullable=True),
        sa.Column("received_on", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_stock_batches_id"), "stock_batches", ["id"], unique=False)
    op.create_index(op.f("ix_stock_batches_ingredient_id"), "stock_batches", ["ingredient_id"], unique=False)

    op.create_table(
        "market_prices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("price", sa.Float(), nullable=False),
        sa.Column("recorded_on", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_prices_id"), "market_prices", ["id"], unique=False)
    op.create_index(op.f("ix_market_prices_ingredient_id"), "market_prices", ["ingredient_id"], unique=False)

    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("movement_type", sa.String(length=50), nullable=False),
        sa.Column("quantity_delta", sa.Float(), nullable=False),
        sa.Column("unit_cost", sa.Float(), nullable=True),
        sa.Column("reference_type", sa.String(length=50), nullable=True),
        sa.Column("reference_id", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_inventory_movements_id"), "inventory_movements", ["id"], unique=False)
    op.create_index(op.f("ix_inventory_movements_ingredient_id"), "inventory_movements", ["ingredient_id"], unique=False)
    op.create_index(op.f("ix_inventory_movements_movement_type"), "inventory_movements", ["movement_type"], unique=False)

    op.create_table(
        "dishes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("is_combo", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(op.f("ix_dishes_code"), "dishes", ["code"], unique=False)
    op.create_index(op.f("ix_dishes_id"), "dishes", ["id"], unique=False)
    op.create_index(op.f("ix_dishes_name"), "dishes", ["name"], unique=False)

    op.create_table(
        "dish_components",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parent_dish_id", sa.Integer(), nullable=False),
        sa.Column("component_dish_id", sa.Integer(), nullable=False),
        sa.Column("quantity_per_unit", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["component_dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["parent_dish_id"], ["dishes.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parent_dish_id", "component_dish_id", name="uq_component_combo"),
    )
    op.create_index(op.f("ix_dish_components_id"), "dish_components", ["id"], unique=False)
    op.create_index(op.f("ix_dish_components_parent_dish_id"), "dish_components", ["parent_dish_id"], unique=False)

    op.create_table(
        "recipe_sops",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dish_id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("quantity_per_base_unit", sa.Float(), nullable=False),
        sa.Column("base_unit_count", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dish_id", "ingredient_id", "version_number", name="uq_recipe_per_version"),
    )
    op.create_index(op.f("ix_recipe_sops_dish_id"), "recipe_sops", ["dish_id"], unique=False)
    op.create_index(op.f("ix_recipe_sops_id"), "recipe_sops", ["id"], unique=False)
    op.create_index(op.f("ix_recipe_sops_ingredient_id"), "recipe_sops", ["ingredient_id"], unique=False)

    op.create_table(
        "daily_menus",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("meal_service", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("service_date", "meal_service", name="uq_daily_menu_service"),
    )
    op.create_index(op.f("ix_daily_menus_id"), "daily_menus", ["id"], unique=False)
    op.create_index(op.f("ix_daily_menus_meal_service"), "daily_menus", ["meal_service"], unique=False)
    op.create_index(op.f("ix_daily_menus_service_date"), "daily_menus", ["service_date"], unique=False)

    op.create_table(
        "daily_menu_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("daily_menu_id", sa.Integer(), nullable=False),
        sa.Column("dish_id", sa.Integer(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["daily_menu_id"], ["daily_menus.id"]),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_daily_menu_items_daily_menu_id"), "daily_menu_items", ["daily_menu_id"], unique=False)
    op.create_index(op.f("ix_daily_menu_items_dish_id"), "daily_menu_items", ["dish_id"], unique=False)
    op.create_index(op.f("ix_daily_menu_items_id"), "daily_menu_items", ["id"], unique=False)

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("daily_menu_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("placed_at", sa.DateTime(), nullable=False),
        sa.Column("locked_at", sa.DateTime(), nullable=True),
        sa.Column("customer_name", sa.String(length=150), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["daily_menu_id"], ["daily_menus.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_orders_daily_menu_id"), "orders", ["daily_menu_id"], unique=False)
    op.create_index(op.f("ix_orders_id"), "orders", ["id"], unique=False)
    op.create_index(op.f("ix_orders_user_id"), "orders", ["user_id"], unique=False)

    op.create_table(
        "order_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("dish_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_order_items_id"), "order_items", ["id"], unique=False)
    op.create_index(op.f("ix_order_items_order_id"), "order_items", ["order_id"], unique=False)

    op.create_table(
        "production_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("daily_menu_id", sa.Integer(), nullable=False),
        sa.Column("dish_id", sa.Integer(), nullable=False),
        sa.Column("planned_quantity", sa.Float(), nullable=False),
        sa.Column("actual_quantity", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["daily_menu_id"], ["daily_menus.id"]),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_production_batches_daily_menu_id"), "production_batches", ["daily_menu_id"], unique=False)
    op.create_index(op.f("ix_production_batches_id"), "production_batches", ["id"], unique=False)

    op.create_table(
        "stock_consumptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("production_batch_id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("quantity_allocated", sa.Float(), nullable=False),
        sa.Column("quantity_used", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.ForeignKeyConstraint(["production_batch_id"], ["production_batches.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_stock_consumptions_id"), "stock_consumptions", ["id"], unique=False)
    op.create_index(op.f("ix_stock_consumptions_production_batch_id"), "stock_consumptions", ["production_batch_id"], unique=False)

    op.create_table(
        "yield_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("production_batch_id", sa.Integer(), nullable=False),
        sa.Column("actual_yield", sa.Float(), nullable=False),
        sa.Column("remarks_text", sa.String(length=500), nullable=True),
        sa.Column("variance", sa.Float(), nullable=False),
        sa.Column("entered_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["production_batch_id"], ["production_batches.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_yield_entries_id"), "yield_entries", ["id"], unique=False)
    op.create_index(op.f("ix_yield_entries_production_batch_id"), "yield_entries", ["production_batch_id"], unique=False)

    op.create_table(
        "waste_decompositions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("yield_entry_id", sa.Integer(), nullable=False),
        sa.Column("ingredient_id", sa.Integer(), nullable=False),
        sa.Column("wasted_quantity", sa.Float(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["ingredient_id"], ["ingredients.id"]),
        sa.ForeignKeyConstraint(["yield_entry_id"], ["yield_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_waste_decompositions_id"), "waste_decompositions", ["id"], unique=False)
    op.create_index(op.f("ix_waste_decompositions_yield_entry_id"), "waste_decompositions", ["yield_entry_id"], unique=False)

    op.create_table(
        "service_reconciliations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("daily_menu_id", sa.Integer(), nullable=False),
        sa.Column("total_raw_material_used", sa.Float(), nullable=False),
        sa.Column("total_cost", sa.Float(), nullable=False),
        sa.Column("market_cost", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("reconciled_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["daily_menu_id"], ["daily_menus.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_service_reconciliations_daily_menu_id"), "service_reconciliations", ["daily_menu_id"], unique=False)
    op.create_index(op.f("ix_service_reconciliations_id"), "service_reconciliations", ["id"], unique=False)


def downgrade() -> None:
    op.drop_table("service_reconciliations")
    op.drop_table("waste_decompositions")
    op.drop_table("yield_entries")
    op.drop_table("stock_consumptions")
    op.drop_table("production_batches")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("daily_menu_items")
    op.drop_table("daily_menus")
    op.drop_table("recipe_sops")
    op.drop_table("dish_components")
    op.drop_table("dishes")
    op.drop_table("inventory_movements")
    op.drop_table("market_prices")
    op.drop_table("stock_batches")
    op.drop_table("ingredients")
    op.drop_table("users")
    op.drop_table("roles")
