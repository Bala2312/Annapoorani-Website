import json
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.models.inventory import MarketPrice, StockBatch
from app.models.menu import DailyMenu
from app.models.production import ProductionBatch
from app.models.reconciliation import ServiceReconciliation
from app.models.yield_log import YieldEntry
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.sop_service import SOPService


class ReconciliationService:
    """Service layer for service reconciliation and daily summaries."""

    @staticmethod
    def _ingredient_cost(db: Session, ingredient_id: int) -> float:
        stock_batches = (
            db.query(StockBatch)
            .filter(StockBatch.ingredient_id == ingredient_id)
            .order_by(StockBatch.received_on.desc())
            .all()
        )
        total_quantity = sum(float(batch.quantity_received) for batch in stock_batches)
        if total_quantity == 0:
            return 0.0
        value = sum(float(batch.quantity_received) * float(batch.unit_cost) for batch in stock_batches)
        return value / total_quantity

    @staticmethod
    def _market_price(db: Session, ingredient_id: int) -> float:
        price = (
            db.query(MarketPrice)
            .filter(MarketPrice.ingredient_id == ingredient_id)
            .order_by(MarketPrice.recorded_on.desc())
            .first()
        )
        if price is not None:
            return float(price.price)
        return ReconciliationService._ingredient_cost(db, ingredient_id)

    @staticmethod
    def list_service_reconciliations(db: Session):
        rows = (
            db.query(ServiceReconciliation, DailyMenu)
            .join(DailyMenu, DailyMenu.id == ServiceReconciliation.daily_menu_id)
            .order_by(ServiceReconciliation.reconciled_at.desc().nullslast())
            .all()
        )
        return [
            {
                "id": row.id,
                "daily_menu_id": row.daily_menu_id,
                "total_raw_material_used": row.total_raw_material_used,
                "total_cost": row.total_cost,
                "market_cost": row.market_cost,
                "status": row.status,
                "reconciled_at": row.reconciled_at.isoformat() if row.reconciled_at else None,
                "service_date": menu.service_date.isoformat(),
                "meal_service": menu.meal_service,
                "details": json.loads(row.details or "{}"),
            }
            for row, menu in rows
        ]

    @staticmethod
    def get_service_summary(db: Session, daily_menu_id: int):
        row = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == daily_menu_id).first()
        if row is None:
            return {
                "id": None,
                "daily_menu_id": daily_menu_id,
                "total_raw_material_used": 0.0,
                "total_cost": 0.0,
                "market_cost": 0.0,
                "status": "pending",
                "reconciled_at": None,
                "details": {},
            }
        return {
            "id": row.id,
            "daily_menu_id": row.daily_menu_id,
            "total_raw_material_used": row.total_raw_material_used,
            "total_cost": row.total_cost,
            "market_cost": row.market_cost,
            "status": row.status,
            "reconciled_at": row.reconciled_at.isoformat() if row.reconciled_at else None,
            "details": json.loads(row.details or "{}"),
        }

    @staticmethod
    def reconcile_service(db: Session, daily_menu_id: int, commit: bool = True):
        menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if menu is None:
            raise ValueError("Daily menu not found.")

        batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == daily_menu_id).all()
        if not batches:
            raise ValueError("No production batches found for this service.")
        logged_yields = (
            db.query(YieldEntry.id)
            .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
            .filter(ProductionBatch.daily_menu_id == daily_menu_id)
            .count()
        )
        if logged_yields != len(batches):
            raise ValueError("Chef yield logs must be completed for all production batches before reconciliation.")

        usage_by_ingredient: dict[int, dict[str, float]] = defaultdict(
            lambda: {"used": 0.0, "returned": 0.0, "wasted": 0.0, "shortage": 0.0}
        )
        for batch in batches:
            if batch.consumptions:
                for consumption in batch.consumptions:
                    usage = usage_by_ingredient[consumption.ingredient_id]
                    usage["used"] += float(consumption.quantity_used or 0.0)
                    usage["returned"] += float(consumption.quantity_returned or 0.0)
                    usage["wasted"] += float(consumption.quantity_wasted or 0.0)
                    usage["shortage"] += float(consumption.quantity_shortage or 0.0)
                continue
            totals = SOPService.expand_dish_requirements(db, batch.dish_id, float(batch.planned_quantity or 0.0))
            for ingredient_id, required in totals.items():
                usage_by_ingredient[ingredient_id]["used"] += float(required)

        total_raw_material_used = 0.0
        ingredient_details = []
        total_cost = 0.0
        market_cost = 0.0
        for ingredient_id, usage in usage_by_ingredient.items():
            quantity = usage["used"] + usage["wasted"]
            total_raw_material_used += quantity
            ingredient = db.query(Ingredient).filter(Ingredient.id == ingredient_id).first()
            unit_cost = ReconciliationService._ingredient_cost(db, ingredient_id)
            unit_price = ReconciliationService._market_price(db, ingredient_id)
            total_cost += quantity * unit_cost
            market_cost += quantity * unit_price
            ingredient_details.append(
                {
                    "ingredient_id": ingredient_id,
                    "ingredient_name": ingredient.name if ingredient else f"Ingredient {ingredient_id}",
                    "unit": ingredient.unit if ingredient else "",
                    "used": usage["used"],
                    "returned": usage["returned"],
                    "wasted": usage["wasted"],
                    "shortage": usage["shortage"],
                    "stock_consumed": quantity,
                }
            )
        details = {"ingredients": ingredient_details}

        reconciliation = (
            db.query(ServiceReconciliation)
            .filter(ServiceReconciliation.daily_menu_id == daily_menu_id)
            .first()
        )
        if reconciliation is None:
            reconciliation = ServiceReconciliation(
                daily_menu_id=daily_menu_id,
                total_raw_material_used=float(total_raw_material_used),
                total_cost=float(total_cost),
                market_cost=float(market_cost),
                status="reconciled",
                details=json.dumps(details),
                reconciled_at=datetime.now(timezone.utc),
            )
            db.add(reconciliation)
        else:
            reconciliation.total_raw_material_used = float(total_raw_material_used)
            reconciliation.total_cost = float(total_cost)
            reconciliation.market_cost = float(market_cost)
            reconciliation.status = "reconciled"
            reconciliation.details = json.dumps(details)
            reconciliation.reconciled_at = datetime.now(timezone.utc)

        for batch in batches:
            if batch.status in {"yield_recorded", "reconciled"}:
                batch.status = "reconciled"

        AuditService.write_log(
            db,
            action="service_reconciliation",
            entity_type="daily_menu",
            entity_id=daily_menu_id,
            details={"total_raw_material_used": float(total_raw_material_used), "total_cost": float(total_cost), "market_cost": float(market_cost)},
        )
        if total_raw_material_used <= 0:
            NotificationService.create_alert(
                db,
                title="Service Reconciliation",
                category="reconciliation",
                message=f"Service {daily_menu_id} reconciled with no material usage recorded.",
                entity_type="daily_menu",
                entity_id=daily_menu_id,
                commit=False,
            )
        if commit:
            db.commit()
        db.refresh(reconciliation)
        return {
            "id": reconciliation.id,
            "daily_menu_id": reconciliation.daily_menu_id,
            "total_raw_material_used": reconciliation.total_raw_material_used,
            "total_cost": reconciliation.total_cost,
            "market_cost": reconciliation.market_cost,
            "status": reconciliation.status,
            "reconciled_at": reconciliation.reconciled_at.isoformat() if reconciliation.reconciled_at else None,
            "details": json.loads(reconciliation.details or "{}"),
        }
