from datetime import date, datetime, timedelta

from app.db.base import Base
from app.db.database import SessionLocal, engine
from app.models.dish import Dish
from app.models.ai_learning import IngredientLearningSignal, LearningObservation, ModelUpdateLog
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order
from app.models.production import ProductionBatch, StockConsumption
from app.models.recipe import RecipeSOP
from app.models.role import Role
from app.models.user import User
from app.models.yield_log import WasteDecomposition, YieldEntry
from app.services.ai_learning_service import AIService
from app.services.chef_log_service import ChefLogService
from app.services.order_service import OrderService
from app.services.production_service import ProductionService
from app.ml.training import load_champion, train_correction_champion


def setup_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(WasteDecomposition).delete()
        db.query(IngredientLearningSignal).delete()
        db.query(YieldEntry).delete()
        db.query(StockConsumption).delete()
        db.query(ProductionBatch).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(LearningObservation).delete()
        db.query(ModelUpdateLog).delete()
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
        menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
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


def test_phase5_predict_ingredients_uses_sop_baseline_and_history_when_available():
    db = next(setup_db())
    try:
        user = create_user(db)
        tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=20.0, reorder_threshold=2.0)
        onion = Ingredient(code="ONION", name="Onion", unit="kg", category="vegetable", current_stock=15.0, reorder_threshold=2.0)
        dish = Dish(code="CURRY", name="Curry", description="base", is_combo=False, is_active=True)
        db.add_all([tomato, onion, dish])
        db.flush()
        db.add_all(
            [
                RecipeSOP(dish_id=dish.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
                RecipeSOP(dish_id=dish.id, ingredient_id=onion.id, quantity_per_base_unit=0.25, base_unit_count=1, version_number=1),
            ]
        )
        menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
        db.add(menu)
        db.flush()
        db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
        db.commit()

        OrderService.create_order(db, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=2, customer_name="Guest")
        ProductionService.lock_and_allocate_service(db, menu.id)

        baseline = ProductionService.predict_ingredient_requirements(db, menu.id)
        assert baseline["predictions"]
        assert any(item["ingredient_id"] == tomato.id for item in baseline["predictions"])
        assert baseline["status"] in {"ok", "insufficient_data"}

        AIService.record_learning_observation(
            db,
            model_name="demand_forecast",
            model_family="forecast",
            prediction_value=1.0,
            actual_value=1.2,
            ingredient_id=tomato.id,
            dish_id=dish.id,
            observation_type="demand",
        )

        adjusted = ProductionService.predict_ingredient_requirements(db, menu.id)
        tomato_row = next(item for item in adjusted["predictions"] if item["ingredient_id"] == tomato.id)
        assert tomato_row["correction_factor"] > 0.0
        assert tomato_row["predicted_quantity"] >= tomato_row["baseline_quantity"]
    finally:
        db.close()


def test_training_compares_candidates_and_persists_a_champion(tmp_path, monkeypatch):
    import app.ml.training as training

    monkeypatch.setattr(training, "MODEL_ROOT", tmp_path)
    db = next(setup_db())
    try:
        db.query(LearningObservation).delete()
        tomato = Ingredient(code="TOMATO", name="Tomato", unit="kg", category="vegetable", current_stock=10, reorder_threshold=2)
        dish = Dish(code="CURRY", name="Curry", description="base", is_combo=False, is_active=True)
        db.add_all([tomato, dish])
        db.flush()

        for index in range(40):
            created_at = datetime(2026, 1, 1) + timedelta(days=index)
            predicted = 1 + (index % 7) * 0.1
            actual = predicted * (0.6 + created_at.weekday() * 0.06)
            db.add(LearningObservation(
                model_name="ingredient_consumption",
                model_family="forecast",
                observation_type="actual_ingredient_consumption",
                ingredient_id=tomato.id,
                dish_id=dish.id,
                predicted_value=predicted,
                actual_value=actual,
                error=abs(actual - predicted),
                details="{}",
                created_at=created_at,
            ))
        db.commit()

        result = train_correction_champion(db)

        assert result["status"] == "trained"
        assert {"deterministic_baseline", "ridge", "random_forest", "extra_trees", "hist_gradient_boosting", "ada_boost"} <= result["metrics"].keys()
        assert load_champion()["model_name"] == result["model_name"]
    finally:
        db.close()
