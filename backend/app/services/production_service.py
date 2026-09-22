from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.models.ingredient import Ingredient
from backend.app.models.inventory import InventoryMovement
from backend.app.models.menu import DailyMenu
from backend.app.models.order import Order, OrderItem
from backend.app.models.production import ProductionBatch, StockConsumption
from backend.app.services.audit_service import AuditService
from backend.app.services.notification_service import NotificationService
from backend.app.services.order_service import OrderService
from backend.app.services.sop_service import SOPService


class ProductionService:
    """Service layer for production batch allocation."""

    @staticmethod
    def _aggregate_order_demand(db: Session, daily_menu_id: int):
        orders = db.query(Order).filter(Order.daily_menu_id == daily_menu_id).all()
        aggregated: dict[int, int] = defaultdict(int)
        for order in orders:
            if order.status == "cancelled":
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
    def create_production_batches(db: Session, daily_menu_id: int):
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
                existing.planned_quantity = float(quantity)
                existing.status = "planned"
                created_batches.append(existing)
                continue

            batch = ProductionBatch(
                daily_menu_id=daily_menu_id,
                dish_id=dish_id,
                planned_quantity=float(quantity),
                actual_quantity=0.0,
                status="planned",
                created_at=datetime.utcnow(),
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
        current_index = valid_flow.index(batch.status)
        target_index = valid_flow.index(new_status)
        if target_index < current_index:
            raise ValueError(f"Invalid production status transition from {batch.status} to {new_status}.")
        if new_status not in valid_flow:
            raise ValueError(f"Invalid status: {new_status}")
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
    def allocate_inventory_for_service(db: Session, daily_menu_id: int):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")

        requirements = ProductionService.aggregate_requirements_for_service(db, daily_menu_id)["ingredients"]
        allocation_rows = []

        try:
            for requirement in requirements:
                ingredient = db.query(Ingredient).filter(Ingredient.id == requirement["ingredient_id"]).first()
                if ingredient is None:
                    continue
                required = float(requirement["required_quantity"])
                available = float(ingredient.current_stock or 0.0)
                allocated = min(required, available)
                shortage = max(0.0, required - available)

                if ProductionService._movement_exists(db, daily_menu_id, ingredient.id, "ALLOCATION"):
                    allocation_rows.append(
                        {
                            "ingredient_id": ingredient.id,
                            "ingredient_code": ingredient.code,
                            "allocated": 0.0,
                            "shortage": shortage,
                            "available": available,
                            "status": "already_allocated",
                        }
                    )
                    continue

                if allocated > 0:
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
                            notes=f"Shortage recorded for daily menu {daily_menu_id}: {shortage} {ingredient.unit}",
                        )
                    )
                    NotificationService.create_alert(
                        db,
                        message=f"Inventory shortage detected for {ingredient.name}: {shortage} {ingredient.unit} needed for menu {daily_menu_id}.",
                        category="shortage",
                        title="Shortage Alert",
                        entity_type="ingredient",
                        entity_id=ingredient.id,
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
            db.commit()
        except Exception:
            db.rollback()
            raise

        return {"daily_menu_id": daily_menu_id, "allocations": allocation_rows}

    @staticmethod
    def lock_and_allocate_service(db: Session, daily_menu_id: int):
        OrderService.lock_service_orders(db, daily_menu_id)
        requirement_summary = ProductionService.aggregate_requirements_for_service(db, daily_menu_id)
        batches = ProductionService.create_production_batches(db, daily_menu_id)
        allocations = ProductionService.allocate_inventory_for_service(db, daily_menu_id)

        for batch_payload in batches:
            batch = db.query(ProductionBatch).filter(ProductionBatch.id == batch_payload["batch_id"]).first()
            if batch and batch.status == "planned":
                batch.status = "allocated"
            ProductionService.build_stock_consumptions_for_batch(db, batch.id)
        db.commit()

        return {
            "daily_menu_id": daily_menu_id,
            "requirements": requirement_summary,
            "batches": batches,
            "allocations": allocations,
        }

    @staticmethod
    def build_stock_consumptions_for_batch(db: Session, batch_id: int):
        batch = db.query(ProductionBatch).filter(ProductionBatch.id == batch_id).first()
        if not batch:
            raise ValueError("Production batch not found.")

        requirements = ProductionService.aggregate_requirements_for_service(db, batch.daily_menu_id)["ingredients"]
        for requirement in requirements:
            ingredient_id = requirement["ingredient_id"]
            quantity = float(requirement["required_quantity"])
            existing = (
                db.query(StockConsumption)
                .filter(StockConsumption.production_batch_id == batch.id, StockConsumption.ingredient_id == ingredient_id)
                .first()
            )
            if existing:
                existing.quantity_allocated = quantity
                continue
            db.add(
                StockConsumption(
                    production_batch_id=batch.id,
                    ingredient_id=ingredient_id,
                    quantity_allocated=quantity,
                    quantity_used=0.0,
                )
            )
        db.commit()
        return {"batch_id": batch.id, "consumptions": len(requirements)}
