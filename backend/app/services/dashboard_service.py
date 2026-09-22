from collections import defaultdict

from sqlalchemy.orm import Session

from backend.app.models.dish import Dish
from backend.app.models.ingredient import Ingredient
from backend.app.models.inventory import InventoryMovement
from backend.app.models.menu import DailyMenu
from backend.app.models.production import ProductionBatch, StockConsumption
from backend.app.models.reconciliation import ServiceReconciliation
from backend.app.models.yield_log import WasteDecomposition, YieldEntry
from backend.app.services.production_service import ProductionService
from backend.app.services.reporting_service import EODValidationService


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
            raise ValueError("No daily menu found.")

        total_orders = sum(item.quantity for order in menu.orders for item in order.items)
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

        to_use = []
        requirement_rows = ProductionService.aggregate_requirements_for_service(db, menu.id)["ingredients"] if menu else []
        if requirement_rows:
            for requirement in requirement_rows:
                ingredient = db.query(Ingredient).filter(Ingredient.id == requirement["ingredient_id"]).first()
                if not ingredient:
                    continue
                required_quantity = float(requirement["required_quantity"])
                available_quantity = float(ingredient.current_stock or 0.0)
                shortage_quantity = max(0.0, required_quantity - available_quantity)
                to_use.append(
                    {
                        "ingredient_id": ingredient.id,
                        "ingredient_name": ingredient.name,
                        "required_quantity": required_quantity,
                        "available_quantity": available_quantity,
                        "allocated_quantity": min(required_quantity, available_quantity),
                        "shortage_quantity": shortage_quantity,
                        "allocation_status": "shortage" if shortage_quantity > 0 else "ready",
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
                    available = float(ingredient.current_stock or 0.0)
                    shortage = max(0.0, allocated - available)
                    to_use.append(
                        {
                            "ingredient_id": ingredient.id,
                            "ingredient_name": ingredient.name,
                            "required_quantity": allocated,
                            "available_quantity": available,
                            "allocated_quantity": min(allocated, available),
                            "shortage_quantity": shortage,
                            "allocation_status": "shortage" if shortage > 0 else "ready",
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
            "daily_menu_id": menu.id,
            "orders": total_orders,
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
                "ready": eod_status["ready"],
                "errors": eod_status["errors"],
                "warnings": eod_status["warnings"],
                "missing_yield_entries": eod_status["missing_yield_entries"],
                "unreconciled_services": eod_status["unreconciled_services"],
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
