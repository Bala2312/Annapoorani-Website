"""Leakage-safe candidate training for SOP correction factors."""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import AdaBoostRegressor, ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge

from app.models.ai_learning import LearningObservation, ModelUpdateLog

MIN_OBSERVATIONS = 20
MODEL_ROOT = Path(__file__).resolve().parents[3] / "runtime_models"
# Predictions are made per ingredient for a whole service, where no single dish
# applies, so the dish is not a model input. Older artifacts used LEGACY_FEATURE_SCHEMA.
FEATURE_SCHEMA = ["ingredient_id", "day_of_week", "sop_requirement"]
LEGACY_FEATURE_SCHEMA = ["ingredient_id", "dish_id", "day_of_week", "sop_requirement"]
logger = logging.getLogger(__name__)


def feature_row(schema, *, ingredient_id, day_of_week, sop_requirement, dish_id=0) -> list[float]:
    values = {
        "ingredient_id": float(ingredient_id or 0),
        "dish_id": float(dish_id or 0),
        "day_of_week": float(day_of_week),
        "sop_requirement": float(sop_requirement),
    }
    return [values[name] for name in schema]


def _rows(db):
    rows = db.query(LearningObservation).filter(
        LearningObservation.observation_type == "actual_ingredient_consumption"
    ).order_by(LearningObservation.created_at.asc()).all()
    data = []
    for row in rows:
        baseline = float(row.predicted_value or 0)
        actual = float(row.actual_value or 0)
        if baseline <= 0 or not np.isfinite(baseline) or not np.isfinite(actual) or actual < 0:
            continue
        data.append((row, actual / baseline))
    return data


def _features(rows, schema=FEATURE_SCHEMA):
    return np.array([
        feature_row(
            schema,
            ingredient_id=row.ingredient_id,
            dish_id=row.dish_id,
            day_of_week=row.created_at.weekday(),
            sop_requirement=row.predicted_value,
        )
        for row, _ in rows
    ])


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
    existing = load_champion()
    incumbent_score = scores["deterministic_baseline"]
    incumbent_name = "deterministic_baseline"
    if existing is not None:
        incumbent_x = _features(test, existing.get("feature_schema", LEGACY_FEATURE_SCHEMA))
        incumbent_score = float(np.mean(np.abs(y_test - existing["model"].predict(incumbent_x))))
        incumbent_name = f"existing:{existing.get('version', existing.get('model_name', 'champion'))}"
        scores[incumbent_name] = incumbent_score

    best_candidate = min(fitted, key=lambda name: scores[name])
    if scores[best_candidate] >= incumbent_score:
        status = "baseline_retained" if existing is None else "incumbent_retained"
        _record_training_evaluation(db, status, scores, len(rows), incumbent_name)
        return {
            "available": False,
            "status": status,
            "observations_available": len(rows),
            "metrics": scores,
            "incumbent": incumbent_name,
            "reason": "No candidate strictly outperformed the current model on the later time holdout.",
        }

    champion = best_candidate
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    trained_at = datetime.now(timezone.utc)
    version = trained_at.strftime("%Y%m%d%H%M%S%f")
    path = MODEL_ROOT / f"ingredient_correction_{version}.joblib"
    artifact = {
        "version": version,
        "model": fitted[champion],
        "feature_schema": FEATURE_SCHEMA,
        "model_name": champion,
        "trained_at": trained_at.isoformat(),
        "observations_available": len(rows),
        "metrics": scores,
    }
    joblib.dump(artifact, path)
    pointer_path = MODEL_ROOT / "ingredient_correction_champion.joblib"
    temporary_pointer = MODEL_ROOT / f".champion-{version}.tmp"
    joblib.dump({"path": str(path), "model_name": champion, "version": version, "metrics": scores}, temporary_pointer)
    os.replace(temporary_pointer, pointer_path)
    _record_training_evaluation(db, "promoted", scores, len(rows), champion)
    return {
        "available": True,
        "status": "trained",
        "model_name": champion,
        "version": version,
        "artifact_path": str(path),
        "observations_available": len(rows),
        "metrics": scores,
    }


def load_champion():
    pointer = MODEL_ROOT / "ingredient_correction_champion.joblib"
    if not pointer.exists():
        return None
    meta = joblib.load(pointer)
    path = Path(meta["path"]).resolve()
    try:
        path.relative_to(MODEL_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("Champion artifact path must remain inside the model directory.") from exc
    if not path.is_file():
        return None
    try:
        artifact = joblib.load(path)
    except Exception:  # damaged file or a scikit-learn version it cannot unpickle
        logger.exception("Could not load the ingredient correction model; using history instead.")
        return None
    if not isinstance(artifact, dict) or "model" not in artifact:
        logger.error("Ingredient correction model artifact is malformed; using history instead.")
        return None
    artifact.setdefault("feature_schema", LEGACY_FEATURE_SCHEMA)
    return artifact


def _record_training_evaluation(db, status: str, scores: dict[str, float], observations: int, model_name: str) -> None:
    db.add(
        ModelUpdateLog(
            model_name=model_name,
            model_family="ingredient_consumption",
            update_type="time_holdout_evaluation",
            metric_name="mae_ratio",
            metric_value=float(scores.get(model_name, scores.get("deterministic_baseline", 0.0))),
            status=status,
            details=json.dumps({"metrics": scores, "observations": observations}, sort_keys=True),
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
