import re
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement
from app.models.production import ProductionBatch
from app.models.production import StockConsumption
from app.models.yield_log import WasteDecomposition, YieldEntry
from app.services.audit_service import AuditService
from app.utils.calculations import calculate_variance


class ChefLogService:
    """Service layer for chef yield and waste logging."""

    @staticmethod
    def list_pending_logs(db: Session):
        batches = db.query(ProductionBatch).order_by(ProductionBatch.created_at.asc()).all()
        pending = []
        for batch in batches:
            if db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first() is not None:
                continue
            pending.append(
                {
                    "batch_id": batch.id,
                    "dish_id": batch.dish_id,
                    "daily_menu_id": batch.daily_menu_id,
                    "planned_quantity": batch.planned_quantity,
                    "status": batch.status,
                }
            )
        return pending

    @staticmethod
    def _parse_waste_text(db: Session, remarks_text: str):
        text = (remarks_text or "").strip()
        if not text:
            return []

        ingredient_rows = db.query(Ingredient).filter(Ingredient.is_active.is_(True)).all()
        ingredient_lookup = {}
        for ingredient in ingredient_rows:
            ingredient_lookup[ingredient.name.lower()] = ingredient
            ingredient_lookup[ingredient.code.lower()] = ingredient

        lower_text = text.lower()
        matches: dict[int, float] = {}
        for ingredient in ingredient_rows:
            tokens = [ingredient.name.lower(), ingredient.code.lower()]
            for token in tokens:
                if token not in lower_text:
                    continue
                pattern = re.compile(
                    rf"{re.escape(token)}\s*(?:[:\-]|=)?\s*(?P<quantity>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|gm|l|ml|pcs|piece|pieces)?",
                    re.IGNORECASE,
                )
                match = pattern.search(text)
                if match:
                    matches[ingredient.id] = float(match.group("quantity"))
                    break

        if matches:
            return [{"ingredient_id": ingredient_id, "wasted_quantity": qty} for ingredient_id, qty in matches.items()]

        segments = re.split(r"[;,|\n]+", text)
        parsed: list[dict] = []
        for segment in segments:
            if not segment.strip():
                continue
            for ingredient in ingredient_rows:
                normalized = segment.lower()
                if ingredient.name.lower() not in normalized and ingredient.code.lower() not in normalized:
                    continue
                quantity_match = re.search(r"(?P<quantity>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|gm|l|ml|pcs|piece|pieces)?", segment, re.IGNORECASE)
                if not quantity_match:
                    continue
                parsed.append({"ingredient_id": ingredient.id, "wasted_quantity": float(quantity_match.group("quantity"))})
                break
        return parsed

    @staticmethod
    def record_yield(db: Session, production_batch_id: int, actual_yield: float, remarks_text: str = "", structured_waste: list[dict] | None = None) -> YieldEntry:
        if actual_yield < 0:
            raise ValueError("Actual yield cannot be negative.")

        batch = db.query(ProductionBatch).filter(ProductionBatch.id == production_batch_id).first()
        if not batch:
            raise ValueError("Production batch not found.")
        if db.query(YieldEntry).filter(YieldEntry.production_batch_id == production_batch_id).first() is not None:
            raise ValueError("Yield already recorded for this production batch.")

        variance = calculate_variance(batch.planned_quantity, actual_yield)
        yield_entry = YieldEntry(
            production_batch_id=batch.id,
            actual_yield=float(actual_yield),
            remarks_text=remarks_text or "",
            variance=float(variance),
            entered_at=datetime.now(timezone.utc),
        )
        db.add(yield_entry)
        db.flush()

        batch.actual_quantity = float(actual_yield)
        batch.status = "yield_recorded"

        waste_entries = list(structured_waste or []) or ChefLogService._parse_waste_text(db, remarks_text)
        for waste in waste_entries:
            ingredient = db.query(Ingredient).filter(Ingredient.id == waste.get("ingredient_id")).first()
            if ingredient is None:
                continue
            amount = float(waste.get("wasted_quantity", waste.get("quantity", 0.0)))
            if amount < 0:
                raise ValueError("Waste quantity cannot be negative.")
            existing = (
                db.query(WasteDecomposition)
                .filter(WasteDecomposition.yield_entry_id == yield_entry.id, WasteDecomposition.ingredient_id == ingredient.id)
                .first()
            )
            if existing is not None:
                existing.wasted_quantity = amount
                continue
            db.add(
                WasteDecomposition(
                    yield_entry_id=yield_entry.id,
                    ingredient_id=ingredient.id,
                    wasted_quantity=amount,
                    reason=remarks_text or "",
                )
            )
            consumption = db.query(StockConsumption).filter(StockConsumption.production_batch_id == batch.id, StockConsumption.ingredient_id == ingredient.id).first()
            if consumption is not None:
                consumption.quantity_wasted += amount
                consumption.quantity_used = consumption.quantity_allocated

        for consumption in db.query(StockConsumption).filter(StockConsumption.production_batch_id == batch.id).all():
            consumption.quantity_used = consumption.quantity_allocated

        db.commit()
        db.refresh(yield_entry)
        AuditService.write_log(
            db,
            action="yield_logged",
            entity_type="yield_entry",
            entity_id=yield_entry.id,
            details={"production_batch_id": batch.id, "actual_yield": float(actual_yield), "variance": float(variance)},
        )
        # Learning and reconciliation are triggered only after a durable chef
        # record exists; they never alter the original allocation.
        from app.services.ai_learning_service import AIService
        from app.services.reconciliation_service import ReconciliationService
        AIService.decompose_chef_feedback(db, yield_entry.id)
        pending = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == batch.daily_menu_id).all()
        if pending and all(item.status == "yield_recorded" for item in pending):
            ReconciliationService.reconcile_service(db, batch.daily_menu_id)
        return yield_entry
