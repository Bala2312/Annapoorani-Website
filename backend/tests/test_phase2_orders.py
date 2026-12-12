from datetime import date

import pytest

from app.db.base import Base
from app.db.database import SessionLocal, engine
from app.models.dish import Dish, DishComponent
from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.models.production import ProductionBatch, StockConsumption
from app.models.recipe import RecipeSOP
from app.models.role import Role
from app.models.user import User
from app.services.order_service import OrderService
from app.services.production_service import ProductionService
from app.services.sop_service import SOPService
from app.api.orders import sales_ledger


@pytest.fixture
def db_session():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(InventoryMovement).delete()
        db.query(StockConsumption).delete()
        db.query(ProductionBatch).delete()
        db.query(RecipeSOP).delete()
        db.query(DishComponent).delete()
        db.query(Dish).delete()
        db.query(Ingredient).delete()
        db.query(User).delete()
        db.query(Role).delete()
        db.commit()
        yield db
    finally:
        db.close()


def create_user_with_role(db):
    role = Role(name="manager", description="Manager role")
    db.add(role)
    db.flush()
    user = User(
        username="chef1",
        email="chef1@example.com",
        password_hash="hashed",
        full_name="Chef One",
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def create_daily_menu_with_dish(db, meal_service="lunch"):
    menu = DailyMenu(service_date=date.today(), meal_service=meal_service, status="published")
    db.add(menu)
    db.flush()
    return menu


def test_order_lock_and_bom_allocation_happy_path(db_session):
    user = create_user_with_role(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    base_dish = Dish(code="CURRY", name="Curry", description="Base curry", is_combo=False, is_active=True)
    combo_dish = Dish(code="FULL_MEAL", name="Full Meal", description="Meal combo", is_combo=True, is_active=True)
    db_session.add_all([tomato, onion, base_dish, combo_dish])
    db_session.flush()

    db_session.add_all(
        [
            RecipeSOP(dish_id=base_dish.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
            RecipeSOP(dish_id=base_dish.id, ingredient_id=onion.id, quantity_per_base_unit=0.25, base_unit_count=1, version_number=1),
            DishComponent(parent_dish_id=combo_dish.id, component_dish_id=base_dish.id, quantity_per_unit=1.0),
        ]
    )

    menu = create_daily_menu_with_dish(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=combo_dish.id, display_order=1))
    db_session.commit()

    order = OrderService.create_order(
        db_session,
        daily_menu_id=menu.id,
        user_id=user.id,
        dish_id=combo_dish.id,
        quantity=2,
        customer_name="Alice",
        notes="normal",
    )

    bom = SOPService.expand_bom(db_session, combo_dish.id, 2)
    assert bom["ingredients"][0]["ingredient_code"] in {"TOMATO", "ONION"}
    assert any(item["ingredient_code"] == "TOMATO" and item["required_quantity"] == 1.0 for item in bom["ingredients"])

    result = ProductionService.lock_and_allocate_service(db_session, menu.id)
    order = db_session.query(Order).filter(Order.id == order.id).first()
    assert order.status == "included_in_batch"
    assert menu.status == "locked"
    assert result["allocations"]["allocations"]

    batch = db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
    assert batch is not None
    assert batch.planned_quantity == 2
    assert batch.status == "allocated"

    tomato = db_session.query(Ingredient).filter(Ingredient.code == "TOMATO").first()
    onion = db_session.query(Ingredient).filter(Ingredient.code == "ONION").first()
    assert tomato.current_stock == 9.0
    assert onion.current_stock == 9.5

    movement_rows = db_session.query(InventoryMovement).filter(InventoryMovement.reference_type == "service_lock").all()
    assert any(m.movement_type == "ALLOCATION" for m in movement_rows)

def test_sales_ledger_returns_order_totals_and_daily_summary(db_session):
    user = create_user_with_role(db_session)
    dish = Dish(code="SALES", name="Sales Dish", description="Sales test", is_combo=False, is_active=True)
    db_session.add(dish)
    db_session.flush()
    menu = create_daily_menu_with_dish(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1, unit_price=100))
    db_session.commit()

    order = OrderService.create_order(
        db_session,
        daily_menu_id=menu.id,
        user_id=user.id,
        dish_id=dish.id,
        quantity=2,
        customer_name="Sales Customer",
        notes="Sales ledger test",
    )
    result = sales_ledger(db=db_session)

    assert result["summary"]["order_count"] == 1
    assert result["summary"]["gross_sales"] == 236.0
    assert result["summary"]["net_sales"] == 236.0
    assert result["orders"][0]["id"] == order.id
    assert result["orders"][0]["customer_name"] == "Sales Customer"
    assert result["orders"][0]["subtotal"] == 200.0
    assert result["orders"][0]["gst"] == 36.0
    assert result["orders"][0]["gross_total"] == 236.0
    assert len(result["daily_totals"]) == 1


def test_duplicate_allocation_attempt_is_idempotent(db_session):
    user = create_user_with_role(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=12.0, reorder_threshold=2.0)
    base_dish = Dish(code="CURRY", name="Curry", description="Base curry", is_combo=False, is_active=True)
    db_session.add_all([tomato, base_dish])
    db_session.flush()
    db_session.add(RecipeSOP(dish_id=base_dish.id, ingredient_id=tomato.id, quantity_per_base_unit=1.0, base_unit_count=1, version_number=1))
    menu = create_daily_menu_with_dish(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=base_dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=base_dish.id, quantity=5)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    ProductionService.lock_and_allocate_service(db_session, menu.id)

    tomato = db_session.query(Ingredient).filter(Ingredient.code == "TOMATO").first()
    allocations = db_session.query(InventoryMovement).filter(
        InventoryMovement.reference_type == "service_lock",
        InventoryMovement.movement_type == "ALLOCATION",
    ).all()
    assert tomato.current_stock == 7.0
    assert len(allocations) == 1
    assert db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).count() == 1


def test_invalid_dish_and_locked_modification(db_session):
    user = create_user_with_role(db_session)
    good_dish = Dish(code="BIRYANI", name="Biryani", description="Base dish", is_combo=False, is_active=True)
    invalid_dish = Dish(code="NOODLES", name="Noodles", description="Not on menu", is_combo=False, is_active=True)
    db_session.add_all([good_dish, invalid_dish])
    db_session.flush()

    menu = create_daily_menu_with_dish(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=good_dish.id, display_order=1))
    db_session.commit()

    with pytest.raises(ValueError):
        OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=invalid_dish.id, quantity=2)

    order = OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=good_dish.id, quantity=1)
    OrderService.lock_order(db_session, order.id)

    with pytest.raises(ValueError):
        OrderService.add_order_item(db_session, order.id, good_dish.id, 2)


def test_shortage_is_recorded_without_negative_stock(db_session):
    user = create_user_with_role(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=0.5, reorder_threshold=0.25)
    base_dish = Dish(code="CURRY", name="Curry", description="Base curry", is_combo=False, is_active=True)
    db_session.add_all([tomato, base_dish])
    db_session.flush()
    db_session.add(RecipeSOP(dish_id=base_dish.id, ingredient_id=tomato.id, quantity_per_base_unit=1.5, base_unit_count=1, version_number=1))
    menu = create_daily_menu_with_dish(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=base_dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=base_dish.id, quantity=1)
    OrderService.lock_service_orders(db_session, menu.id)
    result = ProductionService.allocate_inventory_for_service(db_session, menu.id)

    tomato = db_session.query(Ingredient).filter(Ingredient.code == "TOMATO").first()
    assert tomato.current_stock == 0.0
    assert result["allocations"][0]["shortage"] == 1.0
    assert db_session.query(InventoryMovement).filter(InventoryMovement.movement_type == "SHORTAGE").count() == 1


def test_circular_combo_rejected_and_status_transition_validation(db_session):
    dish_a = Dish(code="DISH_A", name="Dish A", description="loop start", is_combo=True, is_active=True)
    dish_b = Dish(code="DISH_B", name="Dish B", description="loop end", is_combo=True, is_active=True)
    db_session.add_all([dish_a, dish_b])
    db_session.flush()

    db_session.add_all([
        DishComponent(parent_dish_id=dish_a.id, component_dish_id=dish_b.id, quantity_per_unit=1.0),
        DishComponent(parent_dish_id=dish_b.id, component_dish_id=dish_a.id, quantity_per_unit=1.0),
    ])
    db_session.commit()

    with pytest.raises(ValueError):
        SOPService.expand_dish_requirements(db_session, dish_a.id, 1.0)

    batch = ProductionBatch(daily_menu_id=1, dish_id=dish_a.id, planned_quantity=2.0, actual_quantity=0.0, status="planned", created_at=None)
    db_session.add(batch)
    db_session.commit()

    batch.status = "allocated"
    db_session.commit()
    with pytest.raises(ValueError):
        ProductionService.set_batch_status(db_session, batch.id, "planned")


def test_sop_expansion_uses_only_the_latest_recipe_version(db_session):
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10, reorder_threshold=2)
    dish = Dish(code="VERSIONED", name="Versioned Dish", description="recipe history", is_combo=False, is_active=True)
    db_session.add_all([tomato, dish])
    db_session.flush()
    db_session.add_all([
        RecipeSOP(dish_id=dish.id, ingredient_id=tomato.id, quantity_per_base_unit=0.25, base_unit_count=1, version_number=1),
        RecipeSOP(dish_id=dish.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=2),
    ])
    db_session.commit()

    requirements = SOPService.expand_dish_requirements(db_session, dish.id, order_quantity=2)

    assert requirements[tomato.id] == 1.0
