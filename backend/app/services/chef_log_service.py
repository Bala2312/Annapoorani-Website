import math
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.models.inventory import InventoryMovement
from app.models.production import ProductionBatch, StockConsumption
from app.models.yield_log import WasteDecomposition, YieldEntry
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.utils.calculations import calculate_variance


class ChefLogService:
    """Service layer for chef yield and waste logging."""

    @staticmethod
    def list_pending_logs(db: Session):
        batches = db.query(ProductionBatch).order_by(ProductionBatch.created_at.asc()).all()
        ingredients = {row.id: row for row in db.query(Ingredient).all()}
        pending = []
        for batch in batches:
            if db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first() is not None:
                continue
            consumptions = (
                db.query(StockConsumption)
                .filter(StockConsumption.production_batch_id == batch.id)
                .order_by(StockConsumption.ingredient_id.asc())
                .all()
            )
            pending.append(
                {
                    "batch_id": batch.id,
                    "dish_id": batch.dish_id,
                    "daily_menu_id": batch.daily_menu_id,
                    "planned_quantity": batch.planned_quantity,
                    "status": batch.status,
                    "ingredients": [
                        {
                            "ingredient_id": item.ingredient_id,
                            "ingredient_name": ingredients[item.ingredient_id].name if item.ingredient_id in ingredients else f"Ingredient {item.ingredient_id}",
                            "unit": ingredients[item.ingredient_id].unit if item.ingredient_id in ingredients else "",
                            "quantity_required": float(item.quantity_required or 0.0),
                            "quantity_allocated": float(item.quantity_allocated or 0.0),
                        }
                        for item in consumptions
                    ],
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
                if match and match.group("unit"):
                    quantity = ChefLogService._convert_quantity(
                        float(match.group("quantity")),
                        match.group("unit"),
                        ingredient.unit,
                    )
                    if quantity is not None:
                        matches[ingredient.id] = quantity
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
                quantity_match = re.search(r"(?P<quantity>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|gm|l|ml|pcs|piece|pieces)\b", segment, re.IGNORECASE)
                if not quantity_match:
                    continue
                quantity = ChefLogService._convert_quantity(
                    float(quantity_match.group("quantity")),
                    quantity_match.group("unit"),
                    ingredient.unit,
                )
                if quantity is not None:
                    parsed.append({"ingredient_id": ingredient.id, "wasted_quantity": quantity})
                break
        return parsed

    @staticmethod
    def _convert_quantity(quantity: float, source_unit: str, target_unit: str) -> float | None:
        normalized = {
            "kg": ("mass", 1000.0),
            "g": ("mass", 1.0),
            "gm": ("mass", 1.0),
            "l": ("volume", 1000.0),
            "ml": ("volume", 1.0),
            "pc": ("count", 1.0),
            "pcs": ("count", 1.0),
            "piece": ("count", 1.0),
            "pieces": ("count", 1.0),
        }
        source = normalized.get(source_unit.strip().lower())
        target = normalized.get(target_unit.strip().lower())
        if source is None or target is None or source[0] != target[0]:
            return None
        return quantity * source[1] / target[1]

    @staticmethod
    def record_yield(
        db: Session,
        production_batch_id: int,
        actual_yield: float,
        remarks_text: str = "",
        structured_waste: list[dict] | None = None,
        structured_usage: list[dict] | None = None,
        actor_user_id: int | None = None,
    ) -> YieldEntry:
        if not math.isfinite(actual_yield) or actual_yield < 0:
            raise ValueError("Actual yield must be finite and non-negative.")

        batch = (
            db.query(ProductionBatch)
            .filter(ProductionBatch.id == production_batch_id)
            .with_for_update()
            .first()
        )
        if not batch:
            raise ValueError("Production batch not found.")
        if db.query(YieldEntry).filter(YieldEntry.production_batch_id == production_batch_id).first() is not None:
            raise ValueError("Yield already recorded for this production batch.")

        consumptions = (
            db.query(StockConsumption)
            .filter(StockConsumption.production_batch_id == batch.id)
            .with_for_update()
            .all()
        )
        consumption_by_ingredient = {row.ingredient_id: row for row in consumptions}
        if structured_usage is not None:
            submitted_ids = [int(item.get("ingredient_id", 0)) for item in structured_usage]
            if len(submitted_ids) != len(set(submitted_ids)):
                raise ValueError("An ingredient can only be recorded once per production batch.")
            if set(submitted_ids) != set(consumption_by_ingredient):
                raise ValueError("Record actual use, returns, and waste for every allocated ingredient.")
            if structured_waste:
                raise ValueError("Use structured usage for all measurements; do not combine it with structured waste.")

        parsed_waste = list(structured_waste or [])
        if not structured_usage and not parsed_waste:
            parsed_waste = ChefLogService._parse_waste_text(db, remarks_text)
        waste_by_ingredient: dict[int, float] = {}
        for item in parsed_waste:
            ingredient_id = int(item.get("ingredient_id", 0))
            quantity = float(item.get("wasted_quantity", item.get("quantity", 0.0)))
            if ingredient_id <= 0 or not math.isfinite(quantity) or quantity < 0:
                raise ValueError("Waste entries require a valid ingredient and a non-negative quantity.")
            if ingredient_id in waste_by_ingredient:
                raise ValueError("An ingredient can only be recorded once in structured waste.")
            waste_by_ingredient[ingredient_id] = quantity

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

        try:
            usage_by_ingredient = {
                int(item["ingredient_id"]): item
                for item in (structured_usage or [])
            }
            if structured_usage is not None and consumptions and not usage_by_ingredient:
                raise ValueError("Actual ingredient usage entries are required.")

            waste_records = dict(waste_by_ingredient)
            usage_audit = []
            for consumption in consumptions:
                ingredient = (
                    db.query(Ingredient)
                    .filter(Ingredient.id == consumption.ingredient_id)
                    .with_for_update()
                    .first()
                )
                if ingredient is None:
                    raise ValueError(f"Ingredient {consumption.ingredient_id} no longer exists.")

                if structured_usage is not None:
                    entry = usage_by_ingredient[consumption.ingredient_id]
                    used = float(entry.get("quantity_used", 0.0))
                    returned = float(entry.get("quantity_returned", 0.0))
                    wasted = float(entry.get("quantity_wasted", 0.0))
                    source = "measured"
                else:
                    used = max(0.0, float(consumption.quantity_allocated) - waste_by_ingredient.get(consumption.ingredient_id, 0.0))
                    returned = 0.0
                    wasted = waste_by_ingredient.get(consumption.ingredient_id, 0.0)
                    source = "estimated"

                if any(not math.isfinite(value) or value < 0 for value in (used, returned, wasted)):
                    raise ValueError("Ingredient usage, return, and waste quantities must be finite and non-negative.")
                if wasted > float(consumption.quantity_allocated) and structured_usage is None:
                    raise ValueError("Recorded waste cannot exceed the quantity allocated.")

                allocated = float(consumption.quantity_allocated or 0.0)
                if returned > max(0.0, allocated - used - wasted) + 1e-9:
                    raise ValueError("Returned quantity cannot exceed the unconsumed allocation.")
                total_reported = used + returned + wasted
                unaccounted = max(0.0, allocated - total_reported)
                overused = max(0.0, used + wasted - allocated)
                stock_after_returns = float(ingredient.current_stock or 0.0) + returned
                extra_deduction = min(overused, max(0.0, stock_after_returns))
                stock_shortage = max(0.0, overused - extra_deduction)
                ingredient.current_stock = stock_after_returns - extra_deduction

                consumption.quantity_used = used
                consumption.quantity_returned = returned
                consumption.quantity_wasted = wasted
                consumption.quantity_shortage = unaccounted + stock_shortage
                consumption.usage_source = source
                usage_audit.append({
                    "ingredient_id": ingredient.id,
                    "quantity_allocated": allocated,
                    "quantity_used": used,
                    "quantity_returned": returned,
                    "quantity_wasted": wasted,
                    "quantity_shortage": consumption.quantity_shortage,
                    "source": source,
                })

                if returned > 0:
                    db.add(
                        InventoryMovement(
                            ingredient_id=ingredient.id,
                            movement_type="PRODUCTION_RETURN",
                            quantity_delta=returned,
                            reference_type="production_batch",
                            reference_id=str(batch.id),
                            notes=f"Unused stock returned after production batch {batch.id}",
                        )
                    )
                if extra_deduction > 0:
                    db.add(
                        InventoryMovement(
                            ingredient_id=ingredient.id,
                            movement_type="PRODUCTION_OVERUSE",
                            quantity_delta=-extra_deduction,
                            reference_type="production_batch",
                            reference_id=str(batch.id),
                            notes=f"Measured use exceeded the allocation for production batch {batch.id}",
                        )
                    )
                if consumption.quantity_shortage > 0:
                    db.add(
                        InventoryMovement(
                            ingredient_id=ingredient.id,
                            movement_type="SHORTAGE",
                            quantity_delta=0.0,
                            reference_type="production_batch",
                            reference_id=str(batch.id),
                            notes=f"Unaccounted or unavailable quantity: {consumption.quantity_shortage} {ingredient.unit}",
                        )
                    )
                    NotificationService.create_alert(
                        db,
                        title="Production inventory variance",
                        category="shortage",
                        message=f"{ingredient.name}: {consumption.quantity_shortage} {ingredient.unit} is unaccounted for or unavailable after batch {batch.id}.",
                        entity_type="production_batch",
                        entity_id=batch.id,
                        commit=False,
                    )

                if wasted > 0:
                    waste_records[ingredient.id] = wasted

            for ingredient_id, amount in waste_records.items():
                if amount <= 0:
                    continue
                if consumptions and ingredient_id not in consumption_by_ingredient:
                    raise ValueError("Waste can only be recorded for an ingredient in this production batch.")
                if db.query(Ingredient.id).filter(Ingredient.id == ingredient_id).first() is None:
                    raise ValueError(f"Waste ingredient {ingredient_id} no longer exists.")
                db.add(
                    WasteDecomposition(
                        yield_entry_id=yield_entry.id,
                        ingredient_id=ingredient_id,
                        wasted_quantity=amount,
                        reason=remarks_text or "",
                    )
                )

            AuditService.write_log(
                db,
                action="yield_logged",
                entity_type="yield_entry",
                entity_id=yield_entry.id,
                actor_user_id=actor_user_id,
                details={
                    "production_batch_id": batch.id,
                    "actual_yield": float(actual_yield),
                    "variance": float(variance),
                    "remarks": remarks_text or "",
                    "ingredient_usage": usage_audit,
                },
            )

            from app.services.ai_learning_service import AIService
            from app.services.reconciliation_service import ReconciliationService

            AIService.decompose_chef_feedback(db, yield_entry.id)
            batch_count = db.query(ProductionBatch.id).filter(ProductionBatch.daily_menu_id == batch.daily_menu_id).count()
            yield_count = (
                db.query(YieldEntry.id)
                .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
                .filter(ProductionBatch.daily_menu_id == batch.daily_menu_id)
                .count()
            )
            if batch_count and batch_count == yield_count:
                ReconciliationService.reconcile_service(db, batch.daily_menu_id, commit=False)
            db.commit()
        except Exception:
            db.rollback()
            raise

        db.refresh(yield_entry)
        return yield_entry
