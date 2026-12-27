from collections import defaultdict
from datetime import datetime, timezone
import json

from sqlalchemy.orm import Session

from app.core.config import CLOUDFLARE_WORKERS
from app.models.ai_learning import LearningObservation
from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement
from app.models.menu import DailyMenu
from app.models.order import Order
from app.models.production import ProductionBatch, StockConsumption
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.order_service import OrderService
from app.services.sop_service import SOPService


class ProductionService:
    """Service layer for production batch allocation."""

    @staticmethod
    def _aggregate_order_demand(db: Session, daily_menu_id: int):
        orders = db.query(Order).filter(Order.daily_menu_id == daily_menu_id).all()
        aggregated: dict[int, int] = defaultdict(int)
        for order in orders:
            if order.status in {"cancelled", "payment_pending"}:
                continue
            for item in order.items:
                aggregated[item.dish_id] += int(item.quantity)
        return dict(aggregated)

    @staticmethod
    def aggregate_requirements_for_service(db: Session, daily_menu_id: int):
        dish_totals = ProductionService._aggregate_order_demand(db, daily_menu_id)
        ingredient_totals: dict[int, float] = defaultdict(float)

        for dish_id, quantity in dish_totals.items():
            requirement_map = SOPService.expand_dish_requirements(db, dish_id, float(quantity))
            for ingredient_id, required in requirement_map.items():
                ingredient_totals[ingredient_id] += required

        rows = []
        for ingredient_id, required in sorted(ingredient_totals.items(), key=lambda item: item[1], reverse=True):
            ingredient = db.query(Ingredient).filter(Ingredient.id == ingredient_id).first()
            if ingredient is None:
                continue
            rows.append(
                {
                    "ingredient_id": ingredient_id,
                    "ingredient_code": ingredient.code,
                    "ingredient_name": ingredient.name,
                    "unit": ingredient.unit,
                    "required_quantity": round(required, 4),
                }
            )
        return {"daily_menu_id": daily_menu_id, "ingredients": rows}

    @staticmethod
    def predict_ingredient_requirements(db: Session, daily_menu_id: int, model_name: str = "demand_forecast") -> dict:
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status != "locked":
            raise ValueError("Daily menu must be locked before ingredient prediction.")

        requirement_summary = ProductionService.aggregate_requirements_for_service(db, daily_menu_id)
        ingredient_rows = requirement_summary.get("ingredients", [])
        if not ingredient_rows:
            return {
                "daily_menu_id": daily_menu_id,
                "status": "insufficient_data",
                "predictions": [],
                "message": "No ingredient requirements are available for this service yet.",
            }

        history_by_ingredient: dict[int, list[LearningObservation]] = defaultdict(list)
        historical_rows = db.query(LearningObservation).filter(
            LearningObservation.model_name == model_name,
            LearningObservation.observation_type == "actual_ingredient_consumption",
        ).all()
        for row in historical_rows:
            if row.ingredient_id is not None:
                history_by_ingredient[int(row.ingredient_id)].append(row)

        champion = None
        feature_row = None
        if not CLOUDFLARE_WORKERS:
            try:
                from app.ml.training import feature_row, load_champion

                champion = load_champion()
            except (ImportError, ValueError):
                champion = None
        predictions = []
        statuses = []
        for row in ingredient_rows:
            ingredient_id = int(row["ingredient_id"])
            baseline_quantity = float(row["required_quantity"])
            observations = history_by_ingredient.get(ingredient_id, [])
            ratios = []
            for observation in observations:
                predicted = float(observation.predicted_value or 0.0)
                actual = float(observation.actual_value or 0.0)
                if predicted > 0:
                    ratios.append(actual / predicted)
            correction_factor = None
            if champion is not None:
                try:
                    feature = [feature_row(
                        champion["feature_schema"],
                        ingredient_id=ingredient_id,
                        day_of_week=daily_menu.service_date.weekday(),
                        sop_requirement=baseline_quantity,
                    )]
                    correction_factor = max(0.0, float(champion["model"].predict(feature)[0]))
                    source = f"trained_ml:{champion['model_name']}"
                except Exception:  # never let a bad model block the kitchen
                    correction_factor = None
            if correction_factor is None:
                correction_factor = sum(ratios) / len(ratios) if ratios else 1.0
                source = "history_correction" if ratios else "deterministic_sop_baseline"
            corrected_quantity = max(0.0, baseline_quantity * correction_factor)
            status = "ok" if ratios else "insufficient_data"
            statuses.append(status)
            ingredient = db.query(Ingredient).filter(Ingredient.id == ingredient_id).first()
            allocated = -sum(
                float(movement.quantity_delta)
                for movement in db.query(InventoryMovement).filter(
                    InventoryMovement.reference_type == "service_lock",
                    InventoryMovement.reference_id == str(daily_menu_id),
                    InventoryMovement.ingredient_id == ingredient_id,
                    InventoryMovement.movement_type == "ALLOCATION",
                ).all()
            )
            available_quantity = float(ingredient.current_stock or 0.0) + allocated if ingredient else 0.0
            recommended_use = min(corrected_quantity, available_quantity)
            predictions.append(
                {
                    "ingredient_id": ingredient_id,
                    "ingredient_name": row["ingredient_name"],
                    "unit": row["unit"],
                    "baseline_quantity": round(baseline_quantity, 4),
                    "predicted_quantity": round(corrected_quantity, 4),
                    "available_quantity": round(available_quantity, 4),
                    "recommended_use_quantity": round(recommended_use, 4),
                    "shortage_quantity": round(max(0.0, corrected_quantity - available_quantity), 4),
                    "correction_factor": round(correction_factor, 4),
                    "status": status,
                    "source": source,
                }
            )

        overall_status = "ok" if all(status == "ok" for status in statuses) else "insufficient_data"
        return {
            "daily_menu_id": daily_menu_id,
            "status": overall_status,
            "predictions": predictions,
            "message": "Prediction preserves the deterministic SOP baseline; a persisted champion is used only when it is available.",
        }

    @staticmethod
    def create_production_batches(db: Session, daily_menu_id: int, commit: bool = True):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")

        dish_totals = ProductionService._aggregate_order_demand(db, daily_menu_id)
        created_batches = []
        for dish_id, quantity in sorted(dish_totals.items()):
            existing = (
                db.query(ProductionBatch)
                .filter(ProductionBatch.daily_menu_id == daily_menu_id, ProductionBatch.dish_id == dish_id)
                .first()
            )
            if existing is not None:
                if existing.status == "planned":
                    existing.planned_quantity = float(quantity)
                elif existing.planned_quantity != float(quantity):
                    raise ValueError("Production demand cannot change after inventory allocation.")
                created_batches.append(existing)
                continue

            snapshot = SOPService.expand_dish_requirements(db, dish_id, float(quantity))
            batch = ProductionBatch(
                daily_menu_id=daily_menu_id,
                dish_id=dish_id,
                planned_quantity=float(quantity),
                actual_quantity=0.0,
                status="planned",
                sop_snapshot=json.dumps(snapshot),
                created_at=datetime.now(timezone.utc),
            )
            db.add(batch)
            db.flush()
            AuditService.write_log(
                db,
                action="production_batch_created",
                entity_type="production_batch",
                entity_id=batch.id,
                details={"daily_menu_id": daily_menu_id, "dish_id": dish_id, "planned_quantity": float(quantity)},
            )
            created_batches.append(batch)

        if commit:
            db.commit()
        return [
            {
                "batch_id": batch.id,
                "daily_menu_id": batch.daily_menu_id,
                "dish_id": batch.dish_id,
                "planned_quantity": batch.planned_quantity,
                "status": batch.status,
            }
            for batch in created_batches
        ]

    @staticmethod
    def set_batch_status(db: Session, batch_id: int, new_status: str):
        batch = db.query(ProductionBatch).filter(ProductionBatch.id == batch_id).first()
        if not batch:
            raise ValueError("Production batch not found.")

        valid_flow = ["planned", "allocated", "cooking", "yield_recorded", "reconciled"]
        if new_status not in valid_flow:
            raise ValueError(f"Invalid status: {new_status}")
        current_index = valid_flow.index(batch.status)
        target_index = valid_flow.index(new_status)
        if target_index < current_index:
            raise ValueError(f"Invalid production status transition from {batch.status} to {new_status}.")
        if target_index > current_index + 1:
            raise ValueError(f"Invalid production status transition from {batch.status} to {new_status}.")
        batch.status = new_status
        db.commit()
        AuditService.write_log(
            db,
            action="production_status_changed",
            entity_type="production_batch",
            entity_id=batch.id,
            details={"from_status": current_index and valid_flow[current_index], "to_status": new_status},
        )
        return {"batch_id": batch.id, "status": batch.status}

    @staticmethod
    def _movement_exists(db: Session, daily_menu_id: int, ingredient_id: int, movement_type: str) -> bool:
        return (
            db.query(InventoryMovement)
            .filter(
                InventoryMovement.reference_type == "service_lock",
                InventoryMovement.reference_id == str(daily_menu_id),
                InventoryMovement.ingredient_id == ingredient_id,
                InventoryMovement.movement_type == movement_type,
            )
            .first()
            is not None
        )

    @staticmethod
    def allocate_inventory_for_service(db: Session, daily_menu_id: int, commit: bool = True):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).with_for_update().first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status != "locked":
            raise ValueError("Lock service orders before allocating inventory.")

        requirements = ProductionService.aggregate_requirements_for_service(db, daily_menu_id)["ingredients"]
        allocation_rows = []

        try:
            for requirement in requirements:
                ingredient = db.query(Ingredient).filter(Ingredient.id == requirement["ingredient_id"]).with_for_update().first()
                if ingredient is None:
                    continue
                required = float(requirement["required_quantity"])
                available = float(ingredient.current_stock or 0.0)
                allocated = min(required, available)
                shortage = max(0.0, required - available)

                previous_allocation = (
                    db.query(InventoryMovement)
                    .filter(
                        InventoryMovement.reference_type == "service_lock",
                        InventoryMovement.reference_id == str(daily_menu_id),
                        InventoryMovement.ingredient_id == ingredient.id,
                        InventoryMovement.movement_type == "ALLOCATION",
                    )
                    .first()
                )
                if previous_allocation is not None:
                    prior_allocated = -float(previous_allocation.quantity_delta)
                    prior_shortage = (
                        db.query(InventoryMovement)
                        .filter(
                            InventoryMovement.reference_type == "service_lock",
                            InventoryMovement.reference_id == str(daily_menu_id),
                            InventoryMovement.ingredient_id == ingredient.id,
                            InventoryMovement.movement_type == "SHORTAGE",
                        )
                        .first()
                    )
                    allocation_rows.append(
                        {
                            "ingredient_id": ingredient.id,
                            "ingredient_code": ingredient.code,
                            "required": required,
                            "allocated": prior_allocated,
                            "shortage": max(0.0, required - prior_allocated) if prior_shortage else 0.0,
                            "available": available,
                            "status": "already_allocated",
                        }
                    )
                    continue

                ingredient.current_stock = available - allocated
                db.add(
                    InventoryMovement(
                        ingredient_id=ingredient.id,
                        movement_type="ALLOCATION",
                        quantity_delta=-allocated,
                        reference_type="service_lock",
                        reference_id=str(daily_menu_id),
                        notes=f"Allocated for daily menu {daily_menu_id}",
                    )
                )

                if shortage > 0:
                    db.add(
                        InventoryMovement(
                            ingredient_id=ingredient.id,
                            movement_type="SHORTAGE",
                            quantity_delta=0.0,
                            reference_type="service_lock",
                            reference_id=str(daily_menu_id),
                            notes=f"Shortage recorded for daily menu {daily_menu_id}: {shortage:.3f} {ingredient.unit}",
                        )
                    )
                    NotificationService.create_alert(
                        db,
                        message=f"Inventory shortage detected for {ingredient.name}: {shortage:.3f} {ingredient.unit} needed for menu {daily_menu_id}.",
                        category="shortage",
                        title="Shortage Alert",
                        entity_type="ingredient",
                        entity_id=ingredient.id,
                        commit=commit,
                    )

                allocation_rows.append(
                    {
                        "ingredient_id": ingredient.id,
                        "ingredient_code": ingredient.code,
                        "available": available,
                        "required": required,
                        "allocated": allocated,
                        "shortage": shortage,
                    }
                )
                AuditService.write_log(
                    db,
                    action="inventory_allocation",
                    entity_type="ingredient",
                    entity_id=ingredient.id,
                    details={"daily_menu_id": daily_menu_id, "allocated": allocated, "shortage": shortage},
                )
            if commit:
                db.commit()
        except Exception:
            db.rollback()
            raise

        return {"daily_menu_id": daily_menu_id, "allocations": allocation_rows}

    @staticmethod
    def lock_and_allocate_service(db: Session, daily_menu_id: int):
        try:
            OrderService.lock_service_orders(db, daily_menu_id, commit=False)
            requirement_summary = ProductionService.aggregate_requirements_for_service(db, daily_menu_id)
            batches = ProductionService.create_production_batches(db, daily_menu_id, commit=False)
            allocations = ProductionService.allocate_inventory_for_service(db, daily_menu_id, commit=False)

            allocated_by_ingredient = {
                int(row["ingredient_id"]): float(row["allocated"])
                for row in allocations["allocations"]
            }
            prediction_result = ProductionService.predict_ingredient_requirements(db, daily_menu_id)
            predicted_by_ingredient = {
                int(row["ingredient_id"]): float(row["predicted_quantity"])
                for row in prediction_result.get("predictions", [])
            }
            ProductionService.build_stock_consumptions_for_service(
                db,
                daily_menu_id,
                allocated_by_ingredient,
                predicted_by_ingredient,
            )
            for batch_payload in batches:
                batch = db.query(ProductionBatch).filter(ProductionBatch.id == batch_payload["batch_id"]).first()
                if batch and batch.status == "planned":
                    batch.status = "allocated"
            db.commit()
        except Exception:
            db.rollback()
            raise

        return {
            "daily_menu_id": daily_menu_id,
            "requirements": requirement_summary,
            "batches": batches,
            "allocations": allocations,
        }

    @staticmethod
    def build_stock_consumptions_for_service(
        db: Session,
        daily_menu_id: int,
        allocated_by_ingredient: dict[int, float],
        predicted_by_ingredient: dict[int, float] | None = None,
    ):
        predicted_by_ingredient = predicted_by_ingredient or {}
        batches = (
            db.query(ProductionBatch)
            .filter(ProductionBatch.daily_menu_id == daily_menu_id)
            .order_by(ProductionBatch.id.asc())
            .all()
        )
        requirements_by_batch: dict[int, dict[int, float]] = {}
        required_totals: dict[int, float] = defaultdict(float)
        for batch in batches:
            try:
                snapshot = json.loads(batch.sop_snapshot or "{}")
                requirements = {int(key): float(value) for key, value in snapshot.items()}
            except (ValueError, TypeError, AttributeError):
                requirements = SOPService.expand_dish_requirements(db, batch.dish_id, batch.planned_quantity)
            requirements_by_batch[batch.id] = requirements
            for ingredient_id, required in requirements.items():
                required_totals[ingredient_id] += required

        created = 0
        for batch in batches:
            for ingredient_id, required in requirements_by_batch[batch.id].items():
                existing = (
                    db.query(StockConsumption)
                    .filter(
                        StockConsumption.production_batch_id == batch.id,
                        StockConsumption.ingredient_id == ingredient_id,
                    )
                    .first()
                )
                if existing is not None:
                    continue
                total_required = required_totals[ingredient_id]
                service_allocated = float(allocated_by_ingredient.get(ingredient_id, 0.0))
                allocated = service_allocated * required / total_required if total_required > 0 else 0.0
                service_prediction = predicted_by_ingredient.get(ingredient_id)
                batch_prediction = (
                    service_prediction * required / total_required
                    if service_prediction is not None and total_required > 0
                    else None
                )
                db.add(
                    StockConsumption(
                        production_batch_id=batch.id,
                        ingredient_id=ingredient_id,
                        quantity_required=required,
                        predicted_quantity=batch_prediction,
                        quantity_allocated=allocated,
                        quantity_used=0.0,
                        quantity_returned=0.0,
                        quantity_wasted=0.0,
                        quantity_shortage=0.0,
                        usage_source="estimated",
                    )
                )
                created += 1
        return {"daily_menu_id": daily_menu_id, "consumptions": created}
