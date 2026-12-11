import json
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ml.evaluation import evaluate_model
from app.models.ai_learning import ForecastResult, IngredientLearningSignal, LearningObservation, ModelUpdateLog
from app.models.ingredient import Ingredient
from app.models.inventory import MarketPrice
from app.models.production import ProductionBatch, StockConsumption
from app.models.yield_log import WasteDecomposition, YieldEntry


class AIService:
    """Operational AI pipeline built on the deterministic kitchen baseline."""

    @staticmethod
    def record_model_update(
        db: Session,
        model_name: str,
        update_type: str = "incremental",
        model_family: str = "forecast",
        metric_name: str = "mae",
        metric_value: float = 0.0,
        status: str = "ok",
        details: dict | None = None,
        commit: bool = True,
    ) -> dict:
        payload = ModelUpdateLog(
            model_name=model_name,
            model_family=model_family,
            update_type=update_type,
            metric_name=metric_name,
            metric_value=float(metric_value),
            status=status,
            details=json.dumps(details or {}, default=str),
            created_at=datetime.now(timezone.utc),
        )
        db.add(payload)
        db.flush()
        if commit:
            db.commit()
        db.refresh(payload)
        return {
            "id": payload.id,
            "model_name": payload.model_name,
            "model_family": payload.model_family,
            "update_type": payload.update_type,
            "metric_name": payload.metric_name,
            "metric_value": float(payload.metric_value),
            "status": payload.status,
            "details": json.loads(payload.details or "{}"),
            "created_at": payload.created_at.isoformat(),
        }

    @staticmethod
    def record_learning_observation(
        db: Session,
        model_name: str,
        model_family: str,
        prediction_value: float,
        actual_value: float,
        ingredient_id: int | None = None,
        dish_id: int | None = None,
        observation_type: str = "demand",
        details: dict | None = None,
        commit: bool = True,
    ) -> dict:
        error = abs(float(actual_value) - float(prediction_value))
        row = LearningObservation(
            model_name=model_name,
            model_family=model_family,
            observation_type=observation_type,
            ingredient_id=ingredient_id,
            dish_id=dish_id,
            predicted_value=float(prediction_value),
            actual_value=float(actual_value),
            error=float(error),
            details=json.dumps(details or {}, default=str),
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.flush()
        if commit:
            db.commit()
        db.refresh(row)
        AIService.record_model_update(
            db,
            model_name=model_name,
            model_family=model_family,
            update_type="observation",
            metric_name="mae",
            metric_value=error,
            status="recorded",
            details={"observation_type": observation_type, "ingredient_id": ingredient_id, "dish_id": dish_id},
            commit=commit,
        )
        return {
            "id": row.id,
            "model_name": row.model_name,
            "model_family": row.model_family,
            "observation_type": row.observation_type,
            "ingredient_id": row.ingredient_id,
            "dish_id": row.dish_id,
            "predicted_value": float(row.predicted_value),
            "actual_value": float(row.actual_value),
            "error": float(row.error),
            "details": json.loads(row.details or "{}"),
            "created_at": row.created_at.isoformat(),
        }

    @staticmethod
    def _ingredient_portion_for_batch(db: Session, production_batch_id: int) -> dict[int, float]:
        batch = db.query(ProductionBatch).filter(ProductionBatch.id == production_batch_id).first()
        if batch is None:
            return {}
        try:
            snapshot = json.loads(batch.sop_snapshot or "{}")
            if not isinstance(snapshot, dict):
                return {}
            return {
                int(ingredient_id): float(quantity)
                for ingredient_id, quantity in snapshot.items()
            }
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def decompose_chef_feedback(db: Session, yield_entry_id: int) -> list[dict]:
        yield_entry = db.query(YieldEntry).filter(YieldEntry.id == yield_entry_id).first()
        if yield_entry is None:
            raise ValueError("Yield entry not found.")
        batch = db.query(ProductionBatch).filter(ProductionBatch.id == yield_entry.production_batch_id).first()
        if batch:
            AIService.record_learning_observation(
                db,
                model_name="yield_prediction",
                model_family="yield",
                prediction_value=float(batch.planned_quantity),
                actual_value=float(yield_entry.actual_yield),
                dish_id=batch.dish_id,
                observation_type="actual_yield",
                details={
                    "yield_entry_id": yield_entry.id,
                    "remarks": yield_entry.remarks_text or "",
                },
                commit=False,
            )

        measured_consumption = (
            db.query(StockConsumption)
            .filter(
                StockConsumption.production_batch_id == yield_entry.production_batch_id,
                StockConsumption.usage_source == "measured",
                StockConsumption.quantity_shortage <= 1e-9,
            )
            .all()
        )
        for consumption in measured_consumption:
            prediction = float(
                consumption.predicted_quantity
                if consumption.predicted_quantity is not None
                else consumption.quantity_required or 0.0
            )
            actual = float(consumption.quantity_used or 0.0) + float(consumption.quantity_wasted or 0.0)
            if prediction <= 0:
                continue
            AIService.record_learning_observation(
                db,
                model_name="demand_forecast",
                model_family="ingredient_consumption",
                prediction_value=prediction,
                actual_value=actual,
                ingredient_id=consumption.ingredient_id,
                dish_id=batch.dish_id if batch else None,
                observation_type="actual_ingredient_consumption",
                details={
                    "yield_entry_id": yield_entry.id,
                    "planned_yield": float(batch.planned_quantity) if batch else None,
                    "actual_yield": float(yield_entry.actual_yield),
                    "quantity_returned": float(consumption.quantity_returned or 0.0),
                    "quantity_wasted": float(consumption.quantity_wasted or 0.0),
                    "chef_log_remarks": yield_entry.remarks_text or "",
                },
                commit=False,
            )

        rows: list[dict] = []
        waste_entries = (
            db.query(WasteDecomposition)
            .filter(WasteDecomposition.yield_entry_id == yield_entry.id)
            .all()
        )
        for item in waste_entries:
            ingredient_id = int(item.ingredient_id)
            actual = float(item.wasted_quantity)
            history = (
                db.query(IngredientLearningSignal.actual_waste_quantity)
                .filter(IngredientLearningSignal.ingredient_id == ingredient_id)
                .order_by(IngredientLearningSignal.created_at.desc())
                .limit(20)
                .all()
            )
            predicted = (
                sum(float(value[0]) for value in history) / len(history)
                if history
                else 0.0
            )
            signal = IngredientLearningSignal(
                yield_entry_id=yield_entry.id,
                ingredient_id=ingredient_id,
                predicted_waste_quantity=predicted,
                actual_waste_quantity=actual,
                difference=actual - predicted,
                source_text=yield_entry.remarks_text or "",
                created_at=datetime.now(timezone.utc),
            )
            db.add(signal)
            db.flush()
            AIService.record_learning_observation(
                db,
                model_name="ingredient_feedback",
                model_family="learning",
                prediction_value=predicted,
                actual_value=actual,
                ingredient_id=ingredient_id,
                dish_id=batch.dish_id if batch else None,
                observation_type="actual_ingredient_waste",
                details={
                    "yield_entry_id": yield_entry.id,
                    "source_text": yield_entry.remarks_text,
                    "measurement_source": "structured_or_unit-validated_chef_log",
                },
                commit=False,
            )
            rows.append(
                {
                    "id": signal.id,
                    "yield_entry_id": yield_entry.id,
                    "ingredient_id": ingredient_id,
                    "ingredient_name": db.query(Ingredient.name).filter(Ingredient.id == ingredient_id).scalar() or f"Ingredient {ingredient_id}",
                    "predicted_waste_quantity": float(predicted),
                    "actual_waste_quantity": float(actual),
                    "difference": float(actual - predicted),
                    "source_text": yield_entry.remarks_text,
                }
            )
        return rows

    @staticmethod
    def benchmark_models(db: Session, model_names: list[str] | None = None) -> dict:
        observations = db.query(LearningObservation).all()
        if model_names:
            observations = [row for row in observations if row.model_name in model_names]
        if not observations:
            default_names = ["demand_forecast", "yield_prediction"]
            return {
                "available": False,
                "results": [
                    {"model_name": model_name, "metric_name": "mae", "metric_value": 0.0, "status": "not_enough_data"}
                    for model_name in default_names
                ],
                "best_model": None,
                "message": "No learning observations have been recorded yet.",
            }

        grouped: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for row in observations:
            grouped[row.model_name].append((float(row.predicted_value), float(row.actual_value)))

        results = []
        for model_name, items in sorted(grouped.items()):
            predictions = [value for value, _ in items]
            actuals = [value for _, value in items]
            metric_value = evaluate_model(predictions, actuals)
            results.append({
                "model_name": model_name,
                "metric_name": "mae",
                "metric_value": float(metric_value),
                "observations": len(items),
                "status": "healthy" if metric_value <= 0.5 else "monitor",
            })

        best = min(results, key=lambda item: item["metric_value"]) if results else None
        return {
            "available": bool(results),
            "results": results,
            "best_model": best["model_name"] if best else None,
            "message": "Model benchmark computed from recorded learning observations.",
        }

    @staticmethod
    def get_model_health(db: Session, model_name: str | None = None) -> dict:
        all_models = ["demand_forecast", "yield_prediction"]
        if model_name:
            all_models = [model_name]

        rows = db.query(LearningObservation).all()
        if model_name:
            rows = [row for row in rows if row.model_name == model_name]

        grouped: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            grouped[row.model_name].append(float(row.error))
        for model in all_models:
            grouped.setdefault(model, [])

        models = []
        for model in all_models:
            errors = grouped.get(model, [])
            metric = sum(errors) / len(errors) if errors else 0.0
            models.append(
                {
                    "model_name": model,
                    "model_family": "forecast",
                    "metric_name": "mae",
                    "metric_value": float(metric),
                    "observations": len(errors),
                    "status": "healthy" if metric <= 0.5 else "monitor",
                    "needs_retrain": metric > 0.5,
                }
            )

        return {
            "models": models,
            "overall": {
                "model_count": len(models),
                "average_metric": sum(item["metric_value"] for item in models) / len(models) if models else 0.0,
            },
            "message": "Model health is driven by the latest recorded learning observations.",
        }

    @staticmethod
    def record_market_price(db: Session, ingredient_id: int, price: float, recorded_on=None, market: str | None = None, source: str | None = None, status: str = "available") -> dict:
        if price < 0:
            raise ValueError("Market price cannot be negative.")
        item = MarketPrice(
            ingredient_id=ingredient_id,
            price=float(price),
            recorded_on=recorded_on or datetime.now(timezone.utc),
            market=market or "",
            source=source or "",
            status=status,
            modality="market",
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return {
            "id": item.id,
            "ingredient_id": item.ingredient_id,
            "price": float(item.price),
            "recorded_on": item.recorded_on.isoformat(),
            "market": item.market,
            "source": item.source,
            "status": item.status,
        }

    @staticmethod
    def list_observations(db: Session, model_name: str | None = None) -> dict:
        rows = db.query(LearningObservation).all()
        if model_name:
            rows = [row for row in rows if row.model_name == model_name]
        return {
            "observations": [
                {
                    "id": row.id,
                    "model_name": row.model_name,
                    "model_family": row.model_family,
                    "observation_type": row.observation_type,
                    "ingredient_id": row.ingredient_id,
                    "dish_id": row.dish_id,
                    "predicted_value": float(row.predicted_value),
                    "actual_value": float(row.actual_value),
                    "error": float(row.error),
                    "details": json.loads(row.details or "{}"),
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]
        }

    @staticmethod
    def create_forecast(db: Session, ingredient_id: int | None = None, model_name: str = "demand_forecast") -> dict:
        rows = db.query(LearningObservation).filter(LearningObservation.model_name == model_name).all()
        if ingredient_id is not None:
            rows = [row for row in rows if row.ingredient_id == ingredient_id]
        if not rows:
            return {
                "available": False,
                "model_name": model_name,
                "forecast": [],
                "message": "Forecasting is not yet enabled; no ML forecast dataset is available in the current release.",
            }

        total = sum(float(row.actual_value) for row in rows)
        average = total / len(rows)
        purchase_qty = max(0.0, average * 1.25)
        forecast = [{
            "ingredient_id": row.ingredient_id,
            "model_name": row.model_name,
            "predicted_value": float(row.predicted_value),
            "actual_value": float(row.actual_value),
            "suggested_purchase_qty": float(purchase_qty),
        } for row in rows[-5:]]

        db.add(
            ForecastResult(
                ingredient_id=ingredient_id,
                period="weekly",
                prediction_type="demand",
                predicted_value=float(average),
                suggested_purchase_qty=float(purchase_qty),
                actual_value=float(average),
                model_name=model_name,
                created_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        return {"available": True, "model_name": model_name, "forecast": forecast, "suggested_purchase_qty": float(purchase_qty)}
