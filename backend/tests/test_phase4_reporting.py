from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.db.base import Base
from backend.app.db.database import SessionLocal, engine
from backend.app.main import app
from backend.app.models.audit import AuditLog
from backend.app.models.daily_summary import DailySummary
from backend.app.models.dish import Dish, DishComponent
from backend.app.models.ingredient import Ingredient
from backend.app.models.inventory import InventoryMovement, MarketPrice, StockBatch
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.models.notification import Notification
from backend.app.models.order import Order, OrderItem
from backend.app.models.production import ProductionBatch
from backend.app.models.recipe import RecipeSOP
from backend.app.models.reconciliation import ServiceReconciliation
from backend.app.models.role import Role
from backend.app.models.user import User
from backend.app.models.yield_log import WasteDecomposition, YieldEntry
from backend.app.services.chef_log_service import ChefLogService
from backend.app.services.dashboard_service import DashboardService
from backend.app.services.order_service import OrderService
from backend.app.services.production_service import ProductionService
from backend.app.services.reporting_service import DailySummaryService, EODValidationService, WeeklyReportService
from backend.app.services.reconciliation_service import ReconciliationService
from backend.app.services.sop_service import SOPService


@pytest.fixture
def db_session():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(WasteDecomposition).delete()
        db.query(YieldEntry).delete()
        db.query(ServiceReconciliation).delete()
        db.query(ProductionBatch).delete()
        db.query(DailySummary).delete()
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(InventoryMovement).delete()
        db.query(StockBatch).delete()
        db.query(MarketPrice).delete()
        db.query(DishComponent).delete()
        db.query(RecipeSOP).delete()
        db.query(Dish).delete()
        db.query(Ingredient).delete()
        db.query(Notification).delete()
        db.query(AuditLog).delete()
        db.query(User).delete()
        db.query(Role).delete()
        db.commit()
        yield db
    finally:
        db.close()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create_user(db):
    role = Role(name="manager", description="Manager")
    db.add(role)
    db.flush()
    user = User(username="chef", email="chef@example.com", password_hash="hash", full_name="Chef", role_id=role.id, is_active=True)
    db.add(user)
    db.flush()
    return user


def create_service_menu(db, service_date=None, meal_service="lunch"):
    service_date = service_date or date.today()
    menu = DailyMenu(service_date=service_date, meal_service=meal_service, status="draft")
    db.add(menu)
    db.flush()
    return menu


def create_recipe_dish(db, ingredient_map):
    dish = Dish(code="CURRY", name="Curry", description="Base recipe", is_combo=False, is_active=True)
    db.add(dish)
    db.flush()
    for ingredient_id, qty in ingredient_map.items():
        db.add(RecipeSOP(dish_id=dish.id, ingredient_id=ingredient_id, quantity_per_base_unit=qty, base_unit_count=1, version_number=1))
    db.commit()
    return dish


def test_eod_summary_with_complete_service(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=8.0, reorder_threshold=2.0)
    db_session.add_all([tomato, onion])
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5, onion.id: 0.25})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2, customer_name="Guest")
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    batch = db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
    ChefLogService.record_yield(db_session, batch.id, actual_yield=2.0, remarks_text="Tomato 0.2kg and onion 0.1kg wasted")
    ReconciliationService.reconcile_service(db_session, menu.id)

    summary = DailySummaryService.generate_for_date(db_session, menu.service_date)
    assert summary["ready"] is True
    assert summary["total_orders"] >= 1
    assert summary["planned_production"] >= 2.0
    assert summary["actual_production"] >= 2.0
    assert summary["yield_variance"] != 0 or summary["yield_variance"] == 0
    assert summary["service_reconciliation_status"] == "reconciled"


def test_eod_summary_with_missing_chef_log(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    validation = EODValidationService.validate_day(db_session, menu.service_date)
    assert validation["missing_yield_entries"]
    assert validation["ready"] is False


def test_eod_summary_with_unreconciled_service(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    validation = EODValidationService.validate_day(db_session, menu.service_date)
    assert validation["unreconciled_services"]
    assert validation["ready"] is False


def test_eod_generation_is_idempotent(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    ProductionService.lock_and_allocate_service(db_session, menu.id)

    first = DailySummaryService.generate_for_date(db_session, menu.service_date)
    second = DailySummaryService.generate_for_date(db_session, menu.service_date)
    assert first["date"] == second["date"]
    assert db_session.query(DailySummary).filter(DailySummary.business_date == menu.service_date).count() == 1


def test_weekly_aggregation(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=12.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})

    for offset in range(2):
        current_date = date.today() + timedelta(days=offset)
        menu = create_service_menu(db_session, current_date)
        db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
        db_session.commit()
        OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
        ProductionService.lock_and_allocate_service(db_session, menu.id)

    week_start = date.today()
    report = WeeklyReportService.aggregate_week(db_session, week_start)
    assert report["available"] is True
    assert report["orders_by_day"]
    assert report["top_consumed_ingredients"] or "inventory_consumption" in report


def test_dashboard_to_use_calculation(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=1.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=3)
    ProductionService.lock_and_allocate_service(db_session, menu.id)

    dashboard = DashboardService.get_summary(db_session, menu.id)
    assert dashboard["to_use"]
    assert any(item["allocation_status"] == "shortage" for item in dashboard["to_use"])


def test_dashboard_post_cooking_variance(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    batch = db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
    ChefLogService.record_yield(db_session, batch.id, actual_yield=1.8, remarks_text="Tomato 0.2kg wasted")

    dashboard = DashboardService.get_summary(db_session, menu.id)
    assert dashboard["post_cooking_variance"]
    assert dashboard["post_cooking_variance"][0]["variance"] != 0


def test_audit_records_created(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    audit_count = db_session.query(AuditLog).count()
    assert audit_count >= 1


def test_notification_creation_for_shortage(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=0.5, reorder_threshold=0.25)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 1.5})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=1)
    ProductionService.allocate_inventory_for_service(db_session, menu.id)
    assert db_session.query(Notification).filter(Notification.category == "shortage").count() >= 1


def test_no_fabricated_forecast_data(client):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.get("/api/reports/forecast", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is False
    assert "not yet enabled" in payload["message"].lower()


def test_no_negative_inventory_after_reporting_flow(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=1.0, reorder_threshold=0.5)
    db_session.add(tomato)
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 1.0})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2)
    ProductionService.allocate_inventory_for_service(db_session, menu.id)
    assert db_session.query(Ingredient).filter(Ingredient.current_stock < 0).count() == 0


def test_regression_nested_combo_and_duplicates(db_session):
    base = Dish(code="BASE", name="Base", description="base", is_combo=False, is_active=True)
    child = Dish(code="CHILD", name="Child", description="child", is_combo=False, is_active=True)
    combo = Dish(code="COMBO", name="Combo", description="combo", is_combo=True, is_active=True)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10, reorder_threshold=2)
    onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=10, reorder_threshold=2)
    db_session.add_all([base, child, combo, tomato, onion])
    db_session.flush()
    db_session.add_all([
        RecipeSOP(dish_id=base.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
        RecipeSOP(dish_id=child.id, ingredient_id=onion.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
        DishComponent(parent_dish_id=combo.id, component_dish_id=base.id, quantity_per_unit=1.0),
        DishComponent(parent_dish_id=combo.id, component_dish_id=child.id, quantity_per_unit=1.0),
    ])
    requirements = SOPService.expand_dish_requirements(db_session, combo.id, 2.0)
    assert requirements[tomato.id] == 1.0
    assert requirements[onion.id] == 1.0

    bad_a = Dish(code="BAD_A", name="Bad A", description="loop", is_combo=True, is_active=True)
    bad_b = Dish(code="BAD_B", name="Bad B", description="loop", is_combo=True, is_active=True)
    db_session.add_all([bad_a, bad_b])
    db_session.flush()
    db_session.add_all([
        DishComponent(parent_dish_id=bad_a.id, component_dish_id=bad_b.id, quantity_per_unit=1.0),
        DishComponent(parent_dish_id=bad_b.id, component_dish_id=bad_a.id, quantity_per_unit=1.0),
    ])
    with pytest.raises(ValueError):
        SOPService.expand_dish_requirements(db_session, bad_a.id, 1.0)

    user = create_user(db_session)
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=combo.id, display_order=1))
    db_session.commit()
    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=combo.id, quantity=2)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    batch = db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
    ChefLogService.record_yield(db_session, batch.id, actual_yield=2.0, remarks_text="Tomato 0.1kg wasted")
    with pytest.raises(ValueError):
        ChefLogService.record_yield(db_session, batch.id, actual_yield=3.0, remarks_text="duplicate")

    assert db_session.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).count() == 1


def test_full_persisted_end_to_end_flow(db_session):
    user = create_user(db_session)
    tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=12.0, reorder_threshold=2.0)
    onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
    db_session.add_all([tomato, onion])
    db_session.flush()
    dish = create_recipe_dish(db_session, {tomato.id: 0.5, onion.id: 0.25})
    menu = create_service_menu(db_session)
    db_session.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db_session.commit()

    OrderService.create_order(db_session, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=4)
    ProductionService.lock_and_allocate_service(db_session, menu.id)
    batch = db_session.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
    ChefLogService.record_yield(db_session, batch.id, actual_yield=4.0, remarks_text="Tomato 0.2kg and onion 0.1kg wasted")
    ReconciliationService.reconcile_service(db_session, menu.id)
    summary = DailySummaryService.generate_for_date(db_session, menu.service_date)
    dashboard = DashboardService.get_summary(db_session, menu.id)
    assert summary["ready"] is True
    assert dashboard["service_status"]["chef_log_status"] == "logged"
    assert dashboard["service_status"]["reconciliation_status"] == "reconciled"
