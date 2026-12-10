"""Leakage-safe candidate training for SOP correction factors."""
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import AdaBoostRegressor, ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge

from app.models.ai_learning import LearningObservation

MIN_OBSERVATIONS = 20
MODEL_ROOT = Path(__file__).resolve().parents[3] / "runtime_models"


def _rows(db):
    rows = db.query(LearningObservation).filter(
        LearningObservation.observation_type == "production_yield_feedback"
    ).order_by(LearningObservation.created_at.asc()).all()
    data = []
    for row in rows:
        baseline = float(row.predicted_value or 0)
        if baseline <= 0:
            continue
        data.append((row, max(0.0, float(row.actual_value) / baseline)))
    return data


def _features(rows):
    return np.array([[float(row.ingredient_id or 0), float(row.dish_id or 0), float(row.created_at.weekday()), float(row.predicted_value)] for row, _ in rows])


def train_correction_champion(db):
    rows = _rows(db)
    if len(rows) < MIN_OBSERVATIONS:
        return {"available": False, "status": "insufficient_data", "observations_available": len(rows), "minimum_required": MIN_OBSERVATIONS, "reason": "Real ingredient-level observations are required before training."}
    split = max(1, int(len(rows) * .8))
    train, test = rows[:split], rows[split:]
    if not test:
        return {"available": False, "status": "insufficient_data", "observations_available": len(rows), "minimum_required": MIN_OBSERVATIONS + 1, "reason": "A later time holdout is required for validation."}
    x_train, y_train, x_test, y_test = _features(train), np.array([target for _, target in train]), _features(test), np.array([target for _, target in test])
    candidates = {"ridge": Ridge(), "random_forest": RandomForestRegressor(n_estimators=150, random_state=42), "extra_trees": ExtraTreesRegressor(n_estimators=150, random_state=42), "hist_gradient_boosting": HistGradientBoostingRegressor(random_state=42), "ada_boost": AdaBoostRegressor(random_state=42)}
    scores, fitted = {}, {}
    baseline_prediction = np.ones(len(y_test))
    scores["deterministic_baseline"] = float(np.mean(np.abs(y_test - baseline_prediction)))
    for name, model in candidates.items():
        model.fit(x_train, y_train)
        scores[name] = float(np.mean(np.abs(y_test - model.predict(x_test))))
        fitted[name] = model
    champion = min(scores, key=scores.get)
    if champion == "deterministic_baseline":
        return {"available": False, "status": "baseline_retained", "observations_available": len(rows), "metrics": scores, "reason": "No trained candidate beat the deterministic baseline."}
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    path = MODEL_ROOT / f"ingredient_correction_{version}.joblib"
    joblib.dump({"model": fitted[champion], "feature_schema": ["ingredient_id", "dish_id", "day_of_week", "sop_requirement"], "model_name": champion, "trained_at": datetime.now(timezone.utc).isoformat(), "metrics": scores}, path)
    joblib.dump({"path": str(path), "model_name": champion, "metrics": scores}, MODEL_ROOT / "ingredient_correction_champion.joblib")
    return {"available": True, "status": "trained", "model_name": champion, "artifact_path": str(path), "observations_available": len(rows), "metrics": scores}


def load_champion():
    pointer = MODEL_ROOT / "ingredient_correction_champion.joblib"
    if not pointer.exists():
        return None
    meta = joblib.load(pointer)
    path = Path(meta["path"])
    return joblib.load(path) if path.exists() else None
