from collections import defaultdict

from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement
from app.models.menu import DailyMenu
from app.models.production import ProductionBatch, StockConsumption
from app.models.reconciliation import ServiceReconciliation
from app.models.yield_log import WasteDecomposition, YieldEntry
from app.services.production_service import ProductionService
from app.services.reporting_service import EODValidationService


class DashboardService:
    """Service layer for kitchen dashboard summary data."""

    @staticmethod
    def get_summary(db: Session, daily_menu_id: int | None = None):
        menu = None
        if daily_menu_id is not None:
            menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if menu is None:
            menu = db.query(DailyMenu).order_by(DailyMenu.service_date.desc(), DailyMenu.id.desc()).first()
        if menu is None:
            return {
                "service": None,
                "service_date": None,
                "daily_menu_id": None,
                "orders": 0,
                "total_orders": 0,
                "planned_dishes": [],
                "production_batches": [],
                "inventory_allocation_status": "unavailable",
                "to_use": [],
                "post_cooking_variance": [],
                "service_status": {
                    "order_status": "closed",
                    "production_status": "pending",
                    "chef_log_status": "missing",
                    "reconciliation_status": "pending",
                },
                "eod_status": {
                    "ready": False,
                    "can_generate": False,
                    "errors": ["Open a service before generating the daily summary."],
                    "warnings": [],
                    "missing_yield_entries": [],
                    "unreconciled_services": [],
                },
                "status": "pending",
                "summary": {
                    "total_orders": 0,
                    "batches": 0,
                    "yield_logged": 0,
                    "waste_total": 0.0,
                    "reconciled": False,
                },
            }

        total_orders = sum(
            item.quantity
            for order in menu.orders
            if order.status not in {"cancelled", "payment_pending"}
            for item in order.items
        )
        batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
        yield_logged = (
            db.query(YieldEntry)
            .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
            .filter(ProductionBatch.daily_menu_id == menu.id)
            .count()
        )
        waste_total = (
            db.query(WasteDecomposition)
            .join(YieldEntry, YieldEntry.id == WasteDecomposition.yield_entry_id)
            .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
            .filter(ProductionBatch.daily_menu_id == menu.id)
            .with_entities(__import__('sqlalchemy').func.sum(WasteDecomposition.wasted_quantity))
            .scalar() or 0.0
        )
        reconciliation = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()

        # Get ML predictions if menu is locked
        predicted_quantities = {}
        if menu and menu.status == "locked":
            prediction_result = ProductionService.predict_ingredient_requirements(db, menu.id)
            for pred in prediction_result.get("predictions", []):
                predicted_quantities[pred["ingredient_id"]] = {
                    "predicted_quantity": pred["predicted_quantity"],
                    "available_quantity": pred["available_quantity"],
                    "recommended_use_quantity": pred["recommended_use_quantity"],
                    "shortage_quantity": pred["shortage_quantity"],
                    "correction_factor": pred["correction_factor"],
                    "status": pred["status"],
                    "source": pred["source"],
                }

        to_use = []
        requirement_rows = ProductionService.aggregate_requirements_for_service(db, menu.id)["ingredients"] if menu else []
        if requirement_rows:
            for requirement in requirement_rows:
                ingredient = db.query(Ingredient).filter(Ingredient.id == requirement["ingredient_id"]).first()
                if not ingredient:
                    continue
                required_quantity = float(requirement["required_quantity"])
                pred_info = predicted_quantities.get(ingredient.id, {})
                available_quantity = pred_info.get("available_quantity", float(ingredient.current_stock or 0.0))
                predicted_quantity = pred_info.get("predicted_quantity", required_quantity)
                shortage_quantity = pred_info.get("shortage_quantity", max(0.0, required_quantity - available_quantity))
                predicted_shortage = max(0.0, predicted_quantity - available_quantity)

                to_use.append(
                    {
                        "ingredient_id": ingredient.id,
                        "ingredient_name": ingredient.name,
                        "theoretical_quantity": required_quantity,
                        "predicted_quantity": predicted_quantity,
                        "available_quantity": available_quantity,
                        "allocated_quantity": pred_info.get("recommended_use_quantity", min(required_quantity, available_quantity)),
                        "shortage_quantity": shortage_quantity,
                        "predicted_shortage_quantity": predicted_shortage,
                        "allocation_status": "shortage" if shortage_quantity > 0 else "ready",
                        "prediction_status": pred_info.get("status", "unavailable"),
                        "prediction_source": pred_info.get("source", "none"),
                    }
                )
        else:
            for batch in batches:
                requirements = db.query(StockConsumption).filter(StockConsumption.production_batch_id == batch.id).all()
                for row in requirements:
                    ingredient = db.query(Ingredient).filter(Ingredient.id == row.ingredient_id).first()
                    if not ingredient:
                        continue
                    allocated = float(row.quantity_allocated or 0.0)
                    pred_info = predicted_quantities.get(ingredient.id, {})
                    available = pred_info.get("available_quantity", float(ingredient.current_stock or 0.0))
                    predicted_quantity = pred_info.get("predicted_quantity", allocated)
                    shortage = pred_info.get("shortage_quantity", max(0.0, allocated - available))
                    predicted_shortage = max(0.0, predicted_quantity - available)

                    to_use.append(
                        {
                            "ingredient_id": ingredient.id,
                            "ingredient_name": ingredient.name,
                            "theoretical_quantity": allocated,
                            "predicted_quantity": predicted_quantity,
                            "available_quantity": available,
                            "allocated_quantity": pred_info.get("recommended_use_quantity", min(allocated, available)),
                            "shortage_quantity": shortage,
                            "predicted_shortage_quantity": predicted_shortage,
                            "allocation_status": "shortage" if shortage > 0 else "ready",
                            "prediction_status": pred_info.get("status", "unavailable"),
                            "prediction_source": pred_info.get("source", "none"),
                        }
                    )

        variance_rows = []
        for batch in batches:
            entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
            if entry is None:
                continue
            variance_rows.append(
                {
                    "batch_id": batch.id,
                    "dish_id": batch.dish_id,
                    "planned_yield": batch.planned_quantity,
                    "actual_yield": entry.actual_yield,
                    "variance": entry.variance,
                    "waste": sum(float(item.wasted_quantity) for item in entry.waste_records),
                    "remarks": entry.remarks_text,
                }
            )

        eod_status = EODValidationService.validate_day(db, menu.service_date)

        return {
            "service": menu.meal_service,
            "service_date": menu.service_date.isoformat(),
            "daily_menu_id": menu.id,
            "orders": total_orders,
            "total_orders": total_orders,
            "order_count": sum(1 for order in menu.orders if order.status not in {"cancelled", "payment_pending"}),
            "planned_dishes": [
                {"dish_id": batch.dish_id, "planned_quantity": batch.planned_quantity, "status": batch.status}
                for batch in batches
            ],
            "production_batches": [
                {"batch_id": batch.id, "dish_id": batch.dish_id, "status": batch.status, "planned_quantity": batch.planned_quantity}
                for batch in batches
            ],
            "inventory_allocation_status": "ready" if not any(item["shortage_quantity"] > 0 for item in to_use) else "shortage",
            "to_use": to_use,
            "post_cooking_variance": variance_rows,
            "service_status": {
                "order_status": "locked" if menu.status == "locked" else "open",
                "production_status": "ready" if batches else "pending",
                "chef_log_status": "logged" if yield_logged > 0 else "missing",
                "reconciliation_status": reconciliation.status if reconciliation else "pending",
            },
            "eod_status": {
                "ready": eod_status.get("ready", False),
                "can_generate": eod_status.get("can_generate", False),
                "errors": eod_status.get("errors", []),
                "warnings": eod_status.get("warnings", []),
                "missing_yield_entries": eod_status.get("missing_yield_entries", []),
                "unreconciled_services": eod_status.get("unreconciled_services", []),
            },
            "status": "ready" if reconciliation is not None or yield_logged == len(batches) else "pending",
            "summary": {
                "total_orders": total_orders,
                "batches": len(batches),
                "yield_logged": yield_logged,
                "waste_total": float(waste_total or 0.0),
                "reconciled": reconciliation is not None,
            },
        }
