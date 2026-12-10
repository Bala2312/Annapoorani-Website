from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement, StockBatch
from app.services.audit_service import AuditService


class InventoryService:
    """Service layer for stock and purchase operations."""

    @staticmethod
    def get_stock_summary(db: Session):
        items = db.query(Ingredient).all()

        rows = []
        for ingredient in items:
            rows.append(
                {
                    "id": ingredient.id,
                    "sku": ingredient.code,
                    "name": ingredient.name,
                    "category": ingredient.category,
                    "unit": ingredient.unit,
                    "on_hand": ingredient.current_stock,
                    "reorder_level": ingredient.reorder_threshold,
                    "status": "low" if ingredient.current_stock <= ingredient.reorder_threshold else "healthy",
                }
            )
        return {
            "items": rows,
            "summary": {
                "total_items": len(rows),
                "low_stock_items": sum(1 for item in rows if item["status"] == "low"),
            },
        }

    @staticmethod
    def add_purchase_entry(db: Session, entry: dict, created_by: str):
        if not isinstance(entry, dict):
            raise ValueError("A purchase entry is required.")
        ingredient_code = str(entry.get("ingredient_code", entry.get("sku", ""))).strip().upper()
        if not ingredient_code:
            raise ValueError("Ingredient code is required.")
        if entry.get("quantity") is None or entry.get("unit_cost") is None:
            raise ValueError("Purchase quantity and unit cost are required.")
        quantity = float(entry["quantity"])
        unit_cost = float(entry["unit_cost"])
        supplier = str(entry.get("supplier", "")).strip()
        if quantity <= 0 or unit_cost < 0:
            raise ValueError("Purchase quantity must be positive and unit cost cannot be negative.")
        if not supplier:
            raise ValueError("Supplier is required.")

        ingredient = db.query(Ingredient).filter(Ingredient.code == ingredient_code).with_for_update().first()
        if ingredient is None:
            ingredient_name = str(entry.get("ingredient_name", "")).strip()
            unit = str(entry.get("unit", "")).strip()
            if not ingredient_name or not unit:
                raise ValueError("New ingredients require an explicit name and unit.")
            ingredient = Ingredient(
                code=ingredient_code,
                name=ingredient_name,
                unit=unit,
                category=str(entry.get("category", "misc")).strip() or "misc",
                current_stock=0.0,
                reorder_threshold=float(entry.get("reorder_threshold", 0.0)),
            )
            db.add(ingredient)
            db.flush()

        stock_batch = StockBatch(
            ingredient_id=ingredient.id,
            quantity_received=quantity,
            unit_cost=unit_cost,
            supplier=supplier,
            received_on=datetime.now(timezone.utc),
            created_by=created_by,
        )
        db.add(stock_batch)
        db.flush()
        movement = InventoryMovement(
            ingredient_id=ingredient.id,
            movement_type="purchase",
            quantity_delta=quantity,
            unit_cost=unit_cost,
            reference_type="purchase",
            reference_id=str(stock_batch.id),
            notes=f"Bulk purchase from {supplier}",
        )
        ingredient.current_stock += quantity
        db.add(movement)
        AuditService.write_log(
            db,
            action="inventory_purchase",
            entity_type="ingredient",
            entity_id=ingredient.id,
            details={"quantity": quantity, "unit_cost": unit_cost, "supplier": supplier, "stock_batch_id": stock_batch.id},
        )
        db.commit()
        return {
            "message": "Purchase recorded",
            "ingredient": ingredient.name,
            "quantity": quantity,
            "new_stock": ingredient.current_stock,
        }
