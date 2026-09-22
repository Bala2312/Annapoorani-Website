from datetime import date

from backend.app.db.base import Base
from backend.app.db.database import SessionLocal, engine
from backend.app.models.dish import Dish
from backend.app.models.ingredient import Ingredient
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.models.order import Order
from backend.app.models.production import ProductionBatch
from backend.app.models.recipe import RecipeSOP
from backend.app.models.role import Role
from backend.app.models.user import User
from backend.app.models.yield_log import YieldEntry
from backend.app.services.ai_learning_service import AIService
from backend.app.services.chef_log_service import ChefLogService
from backend.app.services.order_service import OrderService
from backend.app.services.production_service import ProductionService


def setup_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(YieldEntry).delete()
        db.query(ProductionBatch).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(RecipeSOP).delete()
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


def test_phase5_learning_engine_records_observations_and_health():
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

        ChefLogService.record_yield(db, batch.id, actual_yield=2.0, remarks_text="Tomato 0.2kg and onion 0.1kg wasted")

        health = AIService.get_model_health(db)
        assert health["models"]
        obs = AIService.record_learning_observation(
            db,
            model_name="yield_prediction",
            model_family="yield",
            prediction_value=2.0,
            actual_value=1.9,
            ingredient_id=tomato.id,
            observation_type="yield",
        )
        assert obs["model_name"] == "yield_prediction"
        assert AIService.get_model_health(db)["models"][0]["model_name"] in {"yield_prediction", "demand_forecast"}

        signals = AIService.decompose_chef_feedback(db, batch.id)
        assert signals
        assert any(item["ingredient_id"] in {tomato.id, onion.id} for item in signals)
    finally:
        db.close()
