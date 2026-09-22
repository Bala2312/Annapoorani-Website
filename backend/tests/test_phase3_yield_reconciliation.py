from datetime import date

from backend.app.db.base import Base
from backend.app.db.database import SessionLocal, engine
from backend.app.models.dish import Dish, DishComponent
from backend.app.models.ingredient import Ingredient
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.models.order import Order
from backend.app.models.production import ProductionBatch
from backend.app.models.recipe import RecipeSOP
from backend.app.models.role import Role
from backend.app.models.user import User
from backend.app.models.yield_log import WasteDecomposition, YieldEntry
from backend.app.services.chef_log_service import ChefLogService
from backend.app.services.dashboard_service import DashboardService
from backend.app.services.order_service import OrderService
from backend.app.services.production_service import ProductionService
from backend.app.services.reconciliation_service import ReconciliationService


def setup_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(WasteDecomposition).delete()
        db.query(YieldEntry).delete()
        db.query(ProductionBatch).delete()
        db.query(DishComponent).delete()
        db.query(RecipeSOP).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(Order).delete()
        db.query(Dish).delete()
        db.query(Ingredient).delete()
        db.query(User).delete()
        db.query(Role).delete()
        db.commit()
        yield db
    finally:
        db.close()


def create_user(db):
    role = Role(name="manager", description="Manager")
    db.add(role)
    db.flush()
    user = User(username="chef", email="chef@example.com", password_hash="hash", full_name="Chef", role_id=role.id, is_active=True)
    db.add(user)
    db.flush()
    return user


def test_phase3_yield_and_reconciliation_flow():
    db = next(setup_db())
    try:
        user = create_user(db)
        tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10.0, reorder_threshold=2.0)
        onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=8.0, reorder_threshold=2.0)
        dish = Dish(code="CURRY", name="Curry", description="base", is_combo=False, is_active=True)
        db.add_all([tomato, onion, dish])
        db.flush()
        db.add_all(
            [
                RecipeSOP(dish_id=dish.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
                RecipeSOP(dish_id=dish.id, ingredient_id=onion.id, quantity_per_base_unit=0.25, base_unit_count=1, version_number=1),
            ]
        )
        menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="draft")
        db.add(menu)
        db.flush()
        db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
        db.commit()

        OrderService.create_order(db, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2, customer_name="Guest")

        ProductionService.lock_and_allocate_service(db, menu.id)
        batch = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).first()
        assert batch is not None

        entry = ChefLogService.record_yield(
            db,
            batch.id,
            actual_yield=2.0,
            remarks_text="Tomato 0.2kg and onion 0.1kg wasted",
        )
        assert entry.variance == -0.0 or abs(entry.variance) <= 0.01
        assert db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).count() == 1
        assert db.query(WasteDecomposition).filter(WasteDecomposition.yield_entry_id == entry.id).count() == 2

        reconciliation = ReconciliationService.reconcile_service(db, menu.id)
        assert reconciliation["daily_menu_id"] == menu.id
        assert reconciliation["status"] == "reconciled"
        assert reconciliation["total_raw_material_used"] > 0

        dashboard = DashboardService.get_summary(db, menu.id)
        assert dashboard["service"] == "lunch"
        assert "summary" in dashboard
        assert "to_use" in dashboard
    finally:
        db.close()
