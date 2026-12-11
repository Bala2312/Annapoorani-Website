"""Service layer for tracking daily summaries and weekly reports."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json

from sqlalchemy.orm import Session

from app.models.daily_summary import DailySummary
from app.models.menu import DailyMenu
from app.models.production import ProductionBatch
from app.models.reconciliation import ServiceReconciliation
from app.models.yield_log import YieldEntry
from app.services.eod_cost_service import EODCostService
from app.models.order import Order


class DailySummaryService:
    @staticmethod
    def get_for_date(db: Session, business_date: date):
        summary = db.query(DailySummary).filter(DailySummary.business_date == business_date).first()
        if summary is None:
            return {"available": False, "business_date": business_date.isoformat(), "message": "No summary generated for this date."}
        return {
            "available": True,
            "business_date": summary.business_date.isoformat(),
            "total_orders": summary.total_orders,
            "total_cost": float(summary.total_cost or 0),
            "total_revenue": float(summary.total_revenue or 0),
            "total_raw_material": float(summary.total_raw_material or 0),
            "service_reconciliation_status": summary.service_reconciliation_status,
            "ready": bool(summary.ready),
            "cost_analysis": json.loads(summary.cost_analysis or "{}"),
            "generated_at": summary.generated_at.isoformat() if summary.generated_at else None,
        }

    @staticmethod
    def generate_for_date(db: Session, business_date: date):
        menus = db.query(DailyMenu).filter(DailyMenu.service_date == business_date).all()
        if not menus:
            raise ValueError("No menus found for this date.")

        reconciliations = []
        for menu in menus:
            reconciliation = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()
            if reconciliation:
                reconciliations.append(reconciliation)

        # Preserve reconciled actual quantities when available; the detailed EOD report
        # separately prices actual chef logs or SOP estimates against dated market data.
        if reconciliations:
            total_cost = sum(float(r.market_cost or 0) for r in reconciliations)
            total_raw_material = sum(float(r.total_raw_material_used or 0) for r in reconciliations)
            reconciliation_status = reconciliations[0].status if reconciliations else "pending"
        else:
            total_cost = 0.0
            total_raw_material = 0.0
            reconciliation_status = "pending"
        cost_analysis = EODCostService.generate(db, business_date, menus)
        total_orders = int(cost_analysis["orders_count"])
        total_cost = float(cost_analysis["known_ingredient_market_cost"])
        total_revenue = float(cost_analysis["known_revenue_subtotal"])

        # Calculate production metrics
        planned_production = 0.0
        actual_production = 0.0
        for menu in menus:
            batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
            for batch in batches:
                planned_production += float(batch.planned_quantity or 0)
                yield_entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
                if yield_entry:
                    actual_production += float(yield_entry.actual_yield or 0)

        existing = db.query(DailySummary).filter(DailySummary.business_date == business_date).first()
        if existing is None:
            summary = DailySummary(
                business_date=business_date,
                total_orders=total_orders,
                total_cost=float(total_cost),
                total_revenue=total_revenue,
                total_raw_material=float(total_raw_material),
                cost_analysis=json.dumps(cost_analysis, sort_keys=True),
                service_reconciliation_status=reconciliation_status,
                ready=True,
                status="generated",
                generated_at=datetime.now(timezone.utc),
            )
            db.add(summary)
        else:
            existing.total_orders = total_orders
            existing.total_cost = float(total_cost)
            existing.total_revenue = total_revenue
            existing.total_raw_material = float(total_raw_material)
            existing.cost_analysis = json.dumps(cost_analysis, sort_keys=True)
            existing.service_reconciliation_status = reconciliation_status
            existing.ready = True
            existing.status = "generated"
            existing.generated_at = datetime.now(timezone.utc)
            summary = existing

        db.commit()
        db.refresh(summary)

        # Build summary with all required fields
        result = {
            "available": True,
            "ready": True,
            "date": business_date.isoformat(),
            "business_date": business_date.isoformat(),
            "total_orders": total_orders,
            "total_cost": float(total_cost),
            "total_revenue": float(summary.total_revenue or 0),
            "total_raw_material": float(total_raw_material),
            "cost_analysis": cost_analysis,
            "planned_production": float(planned_production),
            "actual_production": float(actual_production),
            "yield_variance": float(planned_production - actual_production),
            "service_reconciliation_status": reconciliation_status,
            "generated_at": summary.generated_at.isoformat() if summary.generated_at else None,
        }
        return result


class WeeklyReportService:
    @staticmethod
    def aggregate_week(db: Session, start_date: date):
        from app.models.ingredient import Ingredient
        from app.models.order import Order
        from app.models.production import StockConsumption

        end_date = start_date + timedelta(days=6)
        summaries = db.query(DailySummary).filter(
            DailySummary.business_date >= start_date,
            DailySummary.business_date <= end_date
        ).order_by(DailySummary.business_date.asc()).all()

        # Get menus for the week to calculate orders_by_day even if summaries don't exist
        menus = db.query(DailyMenu).filter(
            DailyMenu.service_date >= start_date,
            DailyMenu.service_date <= end_date
        ).order_by(DailyMenu.service_date.asc()).all()

        if not summaries and not menus:
            return {
                "available": False,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "message": "No daily summaries available for this week."
            }

        # Build orders_by_day from menus
        orders_by_day = []
        for menu in menus:
            total_orders = sum(item.quantity for order in menu.orders for item in order.items)
            orders_by_day.append({
                "date": menu.service_date.isoformat(),
                "meal_service": menu.meal_service,
                "orders": total_orders
            })

        # Calculate top consumed ingredients
        ingredient_consumption = defaultdict(float)
        for menu in menus:
            batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
            for batch in batches:
                consumptions = db.query(StockConsumption).filter(StockConsumption.production_batch_id == batch.id).all()
                for consumption in consumptions:
                    ingredient_consumption[consumption.ingredient_id] += float(consumption.quantity_allocated or 0)

        top_consumed = []
        for ingredient_id, quantity in sorted(ingredient_consumption.items(), key=lambda x: x[1], reverse=True)[:10]:
            ingredient = db.query(Ingredient).filter(Ingredient.id == ingredient_id).first()
            if ingredient:
                top_consumed.append({
                    "ingredient_id": ingredient.id,
                    "ingredient_name": ingredient.name,
                    "total_consumed": float(quantity)
                })

        daily = [
            {
                "date": s.business_date.isoformat(),
                "orders": s.total_orders,
                "cost": float(s.total_cost or 0),
                "raw_material": float(s.total_raw_material or 0)
            }
            for s in summaries
        ]

        return {
            "available": True,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "total_orders": sum(s.total_orders for s in summaries) if summaries else sum(od["orders"] for od in orders_by_day),
            "total_cost": sum(float(s.total_cost or 0) for s in summaries),
            "total_raw_material": sum(float(s.total_raw_material or 0) for s in summaries),
            "daily": daily,
            "orders_by_day": orders_by_day,
            "top_consumed_ingredients": top_consumed,
            "inventory_consumption": ingredient_consumption
        }


class ForecastValidationService:
    """Compares the daily SOP forecast with measured chef-log quantities."""

    @staticmethod
    def validate_day(db: Session, business_date: date) -> dict:
        from app.models.ingredient import Ingredient
        from app.models.production import ProductionBatch, StockConsumption
        from app.models.menu import DailyMenu
        from app.models.yield_log import YieldEntry

        menus = db.query(DailyMenu).filter(DailyMenu.service_date == business_date).all()
        menu_ids = [menu.id for menu in menus]
        batches = db.query(ProductionBatch).filter(
            ProductionBatch.daily_menu_id.in_(menu_ids),
        ).all() if menu_ids else []
        batch_ids = [batch.id for batch in batches]
        all_rows = db.query(StockConsumption).filter(
            StockConsumption.production_batch_id.in_(batch_ids),
        ).all() if batch_ids else []
        yield_batch_ids = {
            row[0]
            for row in db.query(YieldEntry.production_batch_id).filter(
                YieldEntry.production_batch_id.in_(batch_ids),
            ).all()
        } if batch_ids else set()
        ingredient_ids = {row.ingredient_id for row in all_rows}
        ingredients = {
            ingredient.id: ingredient
            for ingredient in db.query(Ingredient).filter(Ingredient.id.in_(ingredient_ids)).all()
        } if ingredient_ids else {}

        measured = [
            row for row in all_rows
            if row.production_batch_id in yield_batch_ids
            and row.usage_source == "measured"
            and row.predicted_quantity is not None
            and float(row.quantity_shortage or 0.0) <= 1e-9
        ]
        comparisons = []
        absolute_errors = []
        percentage_errors = []
        for row in measured:
            predicted = float(row.predicted_quantity)
            actual = float(row.quantity_used or 0.0) + float(row.quantity_wasted or 0.0)
            error = abs(actual - predicted)
            absolute_errors.append(error)
            if predicted:
                percentage_errors.append(error / abs(predicted) * 100)
            comparisons.append({
                "ingredient_id": row.ingredient_id,
                "ingredient_name": ingredients[row.ingredient_id].name if row.ingredient_id in ingredients else f"Ingredient {row.ingredient_id}",
                "unit": ingredients[row.ingredient_id].unit if row.ingredient_id in ingredients else "",
                "predicted_quantity": predicted,
                "actual_quantity": actual,
                "absolute_error": error,
            })

        observation_count = len(comparisons)
        measured_batch_ids = {row.production_batch_id for row in measured}
        return {
            "available": bool(observation_count),
            "business_date": business_date.isoformat(),
            "status": "validated" if observation_count else "pending_actuals",
            "measured_ingredient_count": observation_count,
            "chef_log_batch_count": len(yield_batch_ids),
            "measured_batch_count": len(measured_batch_ids),
            "production_batch_count": len(batches),
            "mean_absolute_error": sum(absolute_errors) / observation_count if observation_count else None,
            "mean_absolute_percentage_error": sum(percentage_errors) / len(percentage_errors) if percentage_errors else None,
            "comparisons": comparisons,
            "message": (
                "Forecast accuracy compares the saved service-lock recommendations with measured Chef Log quantities only."
                if observation_count
                else "Daily accuracy is pending saved forecasts and measured Chef Log entries. No actual values are generated."
            ),
        }


class EODValidationService:
    """End-of-day validation checks for dashboard summary."""

    @staticmethod
    def validate_eod_ready(db: Session, daily_menu_id: int) -> dict:
        """Check if a service is ready for EOD summary generation."""
        menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not menu:
            return {"ready": False, "can_generate": False, "reason": "Menu not found"}

        if menu.status != "locked":
            return {"ready": False, "can_generate": True, "reason": "Menu not locked"}

        reconciliation = db.query(ServiceReconciliation).filter(
            ServiceReconciliation.daily_menu_id == daily_menu_id
        ).first()

        if not reconciliation:
            return {"ready": False, "can_generate": True, "reason": "Service not reconciled"}

        if reconciliation.status != "reconciled":
            return {"ready": False, "can_generate": True, "reason": "Reconciliation incomplete"}

        return {"ready": True, "can_generate": True, "reason": "All validations passed"}

    @staticmethod
    def validate_day(db: Session, business_date: date) -> dict:
        """Check if all services on a date are ready for EOD summary."""
        from app.models.production import ProductionBatch
        from app.models.yield_log import YieldEntry

        menus = db.query(DailyMenu).filter(DailyMenu.service_date == business_date).all()

        if not menus:
            return {
                "ready": False,
                "can_generate": False,
                "reason": "No menus found for date",
                "services": [],
                "errors": [],
                "warnings": [],
                "missing_yield_entries": [],
                "unreconciled_services": []
            }

        services = []
        all_ready = True
        errors = []
        warnings = []
        missing_yield_entries = []
        unreconciled_services = []

        for menu in menus:
            validation = EODValidationService.validate_eod_ready(db, menu.id)
            services.append({
                "menu_id": menu.id,
                "meal_service": menu.meal_service,
                "ready": validation["ready"],
                "reason": validation["reason"]
            })
            if not validation["ready"]:
                all_ready = False
                errors.append({
                    "menu_id": menu.id,
                    "meal_service": menu.meal_service,
                    "error": validation["reason"]
                })

            # Check for missing yield entries
            batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
            for batch in batches:
                yield_entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
                if not yield_entry:
                    missing_yield_entries.append({
                        "menu_id": menu.id,
                        "batch_id": batch.id,
                        "dish_id": batch.dish_id
                    })

            # Check for unreconciled services
            reconciliation = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()
            if not reconciliation or reconciliation.status != "reconciled":
                unreconciled_services.append({
                    "menu_id": menu.id,
                    "meal_service": menu.meal_service
                })

        return {
            "ready": all_ready,
            "can_generate": True,
            "reason": "All services ready" if all_ready else "Some services not ready",
            "services": services,
            "errors": errors,
            "warnings": warnings,
            "missing_yield_entries": missing_yield_entries,
            "unreconciled_services": unreconciled_services
        }
