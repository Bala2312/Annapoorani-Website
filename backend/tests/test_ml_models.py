"""End-to-end checks that every ML piece loads, trains and is used safely."""
from datetime import date, datetime, timedelta

import joblib
import numpy as np
from sklearn.linear_model import Ridge

import app.ml.training as training
from app.ml.evaluation import evaluate_model
from app.ml.feature_engineering import build_history_features
from app.ml.forecasting import moving_average_forecast
from app.ml.model_manager import save_model
from app.ml.yield_prediction import predict_yield
from app.models.ai_learning import LearningObservation
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.recipe import RecipeSOP
from app.services.order_service import OrderService
from app.services.production_service import ProductionService
from test_phase5_ai_learning import create_user, setup_db


def _locked_service(db):
    user = create_user(db)
    rice = Ingredient(code="RICE", name="Rice", unit="kg", category="grain", current_stock=50, reorder_threshold=2)
    dish = Dish(code="PONGAL", name="Pongal", description="base", is_combo=False, is_active=True)
    db.add_all([rice, dish])
    db.flush()
    db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id, quantity_per_base_unit=0.2, base_unit_count=1, version_number=1))
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()
    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db.commit()
    OrderService.create_order(db, daily_menu_id=menu.id, user_id=user.id, dish_id=dish.id, quantity=5, customer_name="Guest")
    ProductionService.lock_and_allocate_service(db, menu.id)
    return rice, dish, menu


def _observations(db, rice, dish, count=40):
    for index in range(count):
        created_at = datetime(2026, 1, 1) + timedelta(days=index)
        predicted = 1 + (index % 7) * 0.1
        actual = predicted * 1.2
        db.add(LearningObservation(
            model_name="demand_forecast", model_family="ingredient_consumption",
            observation_type="actual_ingredient_consumption", ingredient_id=rice.id, dish_id=dish.id,
            predicted_value=predicted, actual_value=actual, error=abs(actual - predicted),
            details="{}", created_at=created_at,
        ))
    db.commit()


def _rice_row(db, menu, rice):
    result = ProductionService.predict_ingredient_requirements(db, menu.id)
    return next(item for item in result["predictions"] if item["ingredient_id"] == rice.id)


def test_trained_model_is_used_for_service_predictions(tmp_path, monkeypatch):
    monkeypatch.setattr(training, "MODEL_ROOT", tmp_path)
    db = next(setup_db())
    try:
        rice, dish, menu = _locked_service(db)
        _observations(db, rice, dish)
        result = training.train_correction_champion(db)
        assert result["status"] == "trained", result
        assert training.load_champion()["feature_schema"] == training.FEATURE_SCHEMA
        row = _rice_row(db, menu, rice)
        assert row["source"].startswith("trained_ml:")
        assert 1.1 < row["correction_factor"] < 1.3  # the kitchen really uses ~20% more rice
    finally:
        db.close()


def test_legacy_four_feature_model_still_predicts(tmp_path, monkeypatch):
    monkeypatch.setattr(training, "MODEL_ROOT", tmp_path)
    model = Ridge().fit(np.array([[1, 1, 0, 1.0], [1, 1, 1, 2.0], [2, 1, 2, 1.0]]), np.array([1.1, 1.1, 1.1]))
    artifact = tmp_path / "ingredient_correction_legacy.joblib"
    joblib.dump({"version": "legacy", "model": model, "model_name": "ridge"}, artifact)
    joblib.dump({"path": str(artifact), "model_name": "ridge", "version": "legacy"}, tmp_path / "ingredient_correction_champion.joblib")
    db = next(setup_db())
    try:
        rice, _, menu = _locked_service(db)
        assert training.load_champion()["feature_schema"] == training.LEGACY_FEATURE_SCHEMA
        row = _rice_row(db, menu, rice)
        assert abs(row["correction_factor"] - 1.1) < 0.05
    finally:
        db.close()


def test_damaged_model_file_falls_back_instead_of_crashing(tmp_path, monkeypatch):
    monkeypatch.setattr(training, "MODEL_ROOT", tmp_path)
    artifact = tmp_path / "ingredient_correction_bad.joblib"
    artifact.write_bytes(b"not a model")
    joblib.dump({"path": str(artifact), "model_name": "ridge", "version": "bad"}, tmp_path / "ingredient_correction_champion.joblib")
    db = next(setup_db())
    try:
        rice, _, menu = _locked_service(db)
        assert training.load_champion() is None
        row = _rice_row(db, menu, rice)
        assert row["correction_factor"] == 1.0
    finally:
        db.close()


def test_helper_models_work(tmp_path):
    assert moving_average_forecast([1, 2, 3, 4], window=2) == 3.5
    assert moving_average_forecast([{"value": 2}, {"actual_value": 4}], window=0) == 3.0
    assert moving_average_forecast([]) == 0.0
    assert predict_yield(10) == 10.0 and predict_yield(10, 8) == 8.0 and predict_yield(-3) == 0.0
    assert evaluate_model([1, 2], [2, 2]) == 0.5
    assert build_history_features([{"actual_value": 3}, "skip"]) == [{"actual_value": 3, "day_of_week": 0, "value": 3}]
    path = save_model({"weights": [1]}, str(tmp_path / "nested" / "m.joblib"))
    assert joblib.load(path) == {"weights": [1]}
