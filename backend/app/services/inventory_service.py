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
        if not items:
            db.add_all(
                [
                    Ingredient(
                        code="TOMATO",
                        name="Tomato",
                        unit="kg",
                        category="vegetable",
                        current_stock=25.0,
                        reorder_threshold=8.0,
                    ),
                    Ingredient(
                        code="ONION",
                        name="Onion",
                        unit="kg",
                        category="vegetable",
                        current_stock=20.0,
                        reorder_threshold=6.0,
                    ),
                    Ingredient(
                        code="CHICKEN",
                        name="Chicken",
                        unit="kg",
                        category="protein",
                        current_stock=18.0,
                        reorder_threshold=5.0,
                    ),
                ]
            )
            db.commit()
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
    def add_purchase_entry(db: Session, entry=None):
        payload = entry or {"ingredient_code": "TOMATO", "quantity": 5, "unit_cost": 2.5, "supplier": "Local Produce Co."}
        ingredient = db.query(Ingredient).filter(Ingredient.code == payload.get("ingredient_code", payload.get("sku"))).first()
        if ingredient is None:
            ingredient = Ingredient(
                code=payload.get("ingredient_code", payload.get("sku", "NEW_ITEM")).upper(),
                name=payload.get("ingredient_name", "New Ingredient"),
                unit=payload.get("unit", "kg"),
                category=payload.get("category", "misc"),
                current_stock=0.0,
                reorder_threshold=payload.get("reorder_threshold", 0.0),
            )
            db.add(ingredient)
            db.flush()

        quantity = float(payload.get("quantity", 0))
        unit_cost = float(payload.get("unit_cost", 0.0))
        supplier = payload.get("supplier", "Unknown")

        stock_batch = StockBatch(
            ingredient_id=ingredient.id,
            quantity_received=quantity,
            unit_cost=unit_cost,
            supplier=supplier,
            received_on=datetime.now(timezone.utc),
            created_by="system",
        )
        movement = InventoryMovement(
            ingredient_id=ingredient.id,
            movement_type="purchase",
            quantity_delta=quantity,
            unit_cost=unit_cost,
            reference_type="purchase",
            reference_id=str(stock_batch.id if stock_batch.id else 0),
            notes=f"Bulk purchase from {supplier}",
        )
        ingredient.current_stock += quantity
        db.add(stock_batch)
        db.add(movement)
        db.commit()
        AuditService.write_log(
            db,
            action="inventory_purchase",
            entity_type="ingredient",
            entity_id=ingredient.id,
            details={"quantity": quantity, "unit_cost": unit_cost, "supplier": supplier},
        )
        return {
            "message": "Purchase recorded",
            "ingredient": ingredient.name,
            "quantity": quantity,
            "new_stock": ingredient.current_stock,
        }
