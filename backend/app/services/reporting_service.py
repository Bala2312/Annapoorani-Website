import json
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.daily_summary import DailySummary
from backend.app.models.dish import Dish
from backend.app.models.ingredient import Ingredient
from backend.app.models.inventory import InventoryMovement, MarketPrice
from backend.app.models.menu import DailyMenu
from backend.app.models.order import Order, OrderItem
from backend.app.models.production import ProductionBatch, StockConsumption
from backend.app.models.reconciliation import ServiceReconciliation
from backend.app.models.yield_log import WasteDecomposition, YieldEntry


class DailySummaryService:
    """Persistent end-of-day summary generation backed by operational records."""

    @staticmethod
    def _json_dict(value):
        if value is None:
            return {}
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return {}
        return value

    @staticmethod
    def _to_json(value):
        return json.dumps(value, default=str)

    @staticmethod
    def generate_for_date(db: Session, business_date: date):
        existing = db.query(DailySummary).filter(DailySummary.business_date == business_date).first()
        if existing is not None:
            return {
                "id": existing.id,
                "date": str(existing.business_date),
                "business_date": str(existing.business_date),
                "total_orders": existing.total_orders,
                "total_order_items": existing.total_order_items,
                "orders_by_service": DailySummaryService._json_dict(existing.orders_by_service),
                "dishes_ordered": DailySummaryService._json_dict(existing.dishes_ordered),
                "planned_production": existing.planned_production,
                "actual_production": existing.actual_production,
                "yield_variance": existing.yield_variance,
                "ingredient_consumption": DailySummaryService._json_dict(existing.ingredient_consumption),
                "waste_quantities": DailySummaryService._json_dict(existing.waste_quantities),
                "shortages": DailySummaryService._json_dict(existing.shortages),
                "allocation_totals": DailySummaryService._json_dict(existing.allocation_totals),
                "service_reconciliation_status": existing.service_reconciliation_status,
                "fulfilled_orders": existing.fulfilled_orders,
                "cancelled_orders": existing.cancelled_orders,
                "unresolved_discrepancies": existing.unresolved_discrepancies,
                "status": existing.status,
                "ready": existing.ready,
                "generated_at": existing.generated_at.isoformat(),
            }

        menus = db.query(DailyMenu).filter(DailyMenu.service_date == business_date).all()
        orders = (
            db.query(Order)
            .join(DailyMenu, DailyMenu.id == Order.daily_menu_id)
            .filter(DailyMenu.service_date == business_date)
            .all()
        )
        total_orders = len(orders)
        total_order_items = sum(sum(item.quantity for item in order.items) for order in orders)

        orders_by_service: dict[str, int] = defaultdict(int)
        dishes_ordered: dict[str, int] = defaultdict(int)
        for order in orders:
            orders_by_service[order.daily_menu.meal_service] = orders_by_service.get(order.daily_menu.meal_service, 0) + 1
            for item in order.items:
                dish = db.query(Dish).filter(Dish.id == item.dish_id).first()
                dish_name = dish.name if dish else f"Dish {item.dish_id}"
                dishes_ordered[dish_name] += int(item.quantity)

        planned_production = 0.0
        actual_production = 0.0
        yield_variance = 0.0
        batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id.in_([menu.id for menu in menus])).all()
        for batch in batches:
            planned_production += float(batch.planned_quantity or 0.0)
            yield_entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
            if yield_entry is not None:
                actual_production += float(yield_entry.actual_yield or 0.0)
                yield_variance += float(yield_entry.variance or 0.0)

        ingredient_consumption: dict[str, float] = defaultdict(float)
        consumptions = (
            db.query(StockConsumption)
            .join(ProductionBatch, ProductionBatch.id == StockConsumption.production_batch_id)
            .filter(ProductionBatch.daily_menu_id.in_([menu.id for menu in menus]))
            .all()
        )
        for row in consumptions:
            ingredient = db.query(Ingredient).filter(Ingredient.id == row.ingredient_id).first()
            key = ingredient.name if ingredient else f"Ingredient {row.ingredient_id}"
            ingredient_consumption[key] += float(row.quantity_used or row.quantity_allocated)

        waste_quantities: dict[str, float] = defaultdict(float)
        for waste in (
            db.query(WasteDecomposition)
            .join(YieldEntry, YieldEntry.id == WasteDecomposition.yield_entry_id)
            .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
            .filter(ProductionBatch.daily_menu_id.in_([menu.id for menu in menus]))
            .all()
        ):
            ingredient = db.query(Ingredient).filter(Ingredient.id == waste.ingredient_id).first()
            key = ingredient.name if ingredient else f"Ingredient {waste.ingredient_id}"
            waste_quantities[key] += float(waste.wasted_quantity or 0.0)

        shortages = defaultdict(float)
        allocation_totals = defaultdict(float)
        for menu in menus:
            allocations = (
                db.query(InventoryMovement)
                .filter(
                    InventoryMovement.reference_type == "service_lock",
                    InventoryMovement.reference_id == str(menu.id),
                )
                .all()
            )
            for movement in allocations:
                if movement.movement_type == "ALLOCATION":
                    allocation_totals[menu.meal_service] += abs(float(movement.quantity_delta or 0.0))
                if movement.movement_type == "SHORTAGE":
                    shortages[menu.meal_service] += float(movement.quantity_delta or 0.0)

        service_reconciliation_status = "reconciled"
        for menu in menus:
            status = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()
            if status is None or status.status != "reconciled":
                service_reconciliation_status = "pending"
                break

        fulfilled_orders = db.query(Order).join(DailyMenu, DailyMenu.id == Order.daily_menu_id).filter(DailyMenu.service_date == business_date, Order.status == "fulfilled").count()
        cancelled_orders = db.query(Order).join(DailyMenu, DailyMenu.id == Order.daily_menu_id).filter(DailyMenu.service_date == business_date, Order.status == "cancelled").count()

        validation = EODValidationService.validate_day(db, business_date)
        unresolved = len(validation["errors"]) + len(validation["missing_yield_entries"]) + len(validation["unreconciled_services"])

        payload = {
            "date": str(business_date),
            "business_date": str(business_date),
            "total_orders": total_orders,
            "total_order_items": total_order_items,
            "orders_by_service": dict(orders_by_service),
            "dishes_ordered": dict(dishes_ordered),
            "planned_production": planned_production,
            "actual_production": actual_production,
            "yield_variance": yield_variance,
            "ingredient_consumption": dict(ingredient_consumption),
            "waste_quantities": dict(waste_quantities),
            "shortages": dict(shortages),
            "allocation_totals": dict(allocation_totals),
            "service_reconciliation_status": service_reconciliation_status,
            "fulfilled_orders": fulfilled_orders,
            "cancelled_orders": cancelled_orders,
            "unresolved_discrepancies": unresolved,
            "status": "ready" if not validation["errors"] and not validation["missing_yield_entries"] and not validation["unreconciled_services"] else "pending",
            "ready": not validation["errors"] and not validation["missing_yield_entries"] and not validation["unreconciled_services"],
            "generated_at": datetime.utcnow().isoformat(),
        }

        summary = DailySummary(
            business_date=business_date,
            total_orders=payload["total_orders"],
            total_order_items=payload["total_order_items"],
            orders_by_service=DailySummaryService._to_json(payload["orders_by_service"]),
            dishes_ordered=DailySummaryService._to_json(payload["dishes_ordered"]),
            planned_production=payload["planned_production"],
            actual_production=payload["actual_production"],
            yield_variance=payload["yield_variance"],
            ingredient_consumption=DailySummaryService._to_json(payload["ingredient_consumption"]),
            waste_quantities=DailySummaryService._to_json(payload["waste_quantities"]),
            shortages=DailySummaryService._to_json(payload["shortages"]),
            allocation_totals=DailySummaryService._to_json(payload["allocation_totals"]),
            service_reconciliation_status=payload["service_reconciliation_status"],
            fulfilled_orders=payload["fulfilled_orders"],
            cancelled_orders=payload["cancelled_orders"],
            unresolved_discrepancies=payload["unresolved_discrepancies"],
            status=payload["status"],
            ready=payload["ready"],
            generated_at=datetime.utcnow(),
        )
        db.add(summary)
        db.commit()
        db.refresh(summary)
        payload["id"] = summary.id
        return payload

    @staticmethod
    def get_for_date(db: Session, business_date: date):
        summary = db.query(DailySummary).filter(DailySummary.business_date == business_date).first()
        if summary is None:
            return DailySummaryService.generate_for_date(db, business_date)
        return {
            "id": summary.id,
            "date": str(summary.business_date),
            "business_date": str(summary.business_date),
            "total_orders": summary.total_orders,
            "total_order_items": summary.total_order_items,
            "orders_by_service": DailySummaryService._json_dict(summary.orders_by_service),
            "dishes_ordered": DailySummaryService._json_dict(summary.dishes_ordered),
            "planned_production": summary.planned_production,
            "actual_production": summary.actual_production,
            "yield_variance": summary.yield_variance,
            "ingredient_consumption": DailySummaryService._json_dict(summary.ingredient_consumption),
            "waste_quantities": DailySummaryService._json_dict(summary.waste_quantities),
            "shortages": DailySummaryService._json_dict(summary.shortages),
            "allocation_totals": DailySummaryService._json_dict(summary.allocation_totals),
            "service_reconciliation_status": summary.service_reconciliation_status,
            "fulfilled_orders": summary.fulfilled_orders,
            "cancelled_orders": summary.cancelled_orders,
            "unresolved_discrepancies": summary.unresolved_discrepancies,
            "status": summary.status,
            "ready": summary.ready,
            "generated_at": summary.generated_at.isoformat(),
        }

    @staticmethod
    def list_for_range(db: Session, start_date: date, end_date: date):
        rows = db.query(DailySummary).filter(DailySummary.business_date >= start_date, DailySummary.business_date <= end_date).order_by(DailySummary.business_date.asc()).all()
        return [DailySummaryService.get_for_date(db, row.business_date) for row in rows]


class EODValidationService:
    """Validation rules for end-of-day readiness and reconciliation quality."""

    @staticmethod
    def validate_day(db: Session, business_date: date):
        menus = db.query(DailyMenu).filter(DailyMenu.service_date == business_date).all()
        errors = []
        warnings = []
        missing_yield_entries = []
        unreconciled_services = []

        if not menus:
            return {
                "ready": False,
                "errors": ["No service menu exists for this date."],
                "warnings": [],
                "missing_yield_entries": [],
                "unreconciled_services": [],
            }

        for menu in menus:
            batch_count = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).count()
            if batch_count == 0:
                warnings.append(f"No production batches exist for {menu.meal_service}.")
            else:
                batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
                for batch in batches:
                    if db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).count() == 0:
                        missing_yield_entries.append({"daily_menu_id": menu.id, "meal_service": menu.meal_service, "batch_id": batch.id, "dish_id": batch.dish_id})

            reconciliation = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()
            if reconciliation is None or reconciliation.status != "reconciled":
                unreconciled_services.append({"daily_menu_id": menu.id, "meal_service": menu.meal_service})

        negative_inventory = (
            db.query(Ingredient)
            .filter(Ingredient.current_stock < 0)
            .count()
        )
        if negative_inventory:
            errors.append("Negative inventory was detected.")

        duplicate_yields = db.query(YieldEntry.production_batch_id).group_by(YieldEntry.production_batch_id).having(func.count(YieldEntry.id) > 1).all()
        if duplicate_yields:
            errors.append("Duplicate yield entries detected for one or more production batches.")

        duplicate_reconciliations = (
            db.query(ServiceReconciliation.daily_menu_id)
            .group_by(ServiceReconciliation.daily_menu_id)
            .having(func.count(ServiceReconciliation.id) > 1)
            .all()
        )
        if duplicate_reconciliations:
            errors.append("Duplicate service reconciliations detected.")

        if db.query(Order).join(DailyMenu, DailyMenu.id == Order.daily_menu_id).filter(DailyMenu.service_date == business_date, Order.status.in_(["placed", "included_in_batch"])) .count():
            warnings.append("Some orders remain active and must be reconciled before EOD is complete.")

        ready = not errors and not missing_yield_entries and not unreconciled_services and negative_inventory == 0
        return {
            "ready": ready,
            "errors": errors,
            "warnings": warnings,
            "missing_yield_entries": missing_yield_entries,
            "unreconciled_services": unreconciled_services,
        }


class WeeklyReportService:
    """Week-level historical aggregation for operational reporting and future AI data ingestion."""

    @staticmethod
    def aggregate_week(db: Session, start_date: date):
        end_date = start_date + timedelta(days=6)
        menus = db.query(DailyMenu).filter(DailyMenu.service_date >= start_date, DailyMenu.service_date <= end_date).all()
        if not menus:
            return {"available": False, "message": "No service history is available for the requested week."}

        daily_orders = defaultdict(int)
        service_orders = defaultdict(int)
        dish_demand = defaultdict(int)
        production_quantity = 0.0
        actual_yield = 0.0
        waste_total = 0.0
        shortage_total = 0.0
        ingredient_totals = defaultdict(float)
        reconciled = 0
        total_services = 0

        for menu in menus:
            total_services += 1
            orders = db.query(Order).filter(Order.daily_menu_id == menu.id).all()
            daily_orders[menu.service_date.isoformat()] = len(orders)
            service_orders[menu.meal_service] = service_orders.get(menu.meal_service, 0) + len(orders)
            for order in orders:
                for item in order.items:
                    dish_demand[item.dish_id] += int(item.quantity)

            batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == menu.id).all()
            for batch in batches:
                production_quantity += float(batch.planned_quantity or 0.0)
                yield_entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
                if yield_entry is not None:
                    actual_yield += float(yield_entry.actual_yield or 0.0)

            waste_rows = (
                db.query(WasteDecomposition)
                .join(YieldEntry, YieldEntry.id == WasteDecomposition.yield_entry_id)
                .join(ProductionBatch, ProductionBatch.id == YieldEntry.production_batch_id)
                .filter(ProductionBatch.daily_menu_id == menu.id)
                .all()
            )
            for row in waste_rows:
                waste_total += float(row.wasted_quantity or 0.0)

            for movement in (
                db.query(InventoryMovement)
                .filter(InventoryMovement.reference_type == "service_lock", InventoryMovement.reference_id == str(menu.id))
                .all()
            ):
                if movement.movement_type == "SHORTAGE":
                    shortage_total += abs(float(movement.quantity_delta or 0.0))

            for consumption in (
                db.query(StockConsumption)
                .join(ProductionBatch, ProductionBatch.id == StockConsumption.production_batch_id)
                .filter(ProductionBatch.daily_menu_id == menu.id)
                .all()
            ):
                ingredient = db.query(Ingredient).filter(Ingredient.id == consumption.ingredient_id).first()
                ingredient_totals[ingredient.name if ingredient else str(consumption.ingredient_id)] += float(consumption.quantity_used or consumption.quantity_allocated)

            reconciliation = db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu.id).first()
            if reconciliation is not None and reconciliation.status == "reconciled":
                reconciled += 1

        top_ingredients = sorted(ingredient_totals.items(), key=lambda x: x[1], reverse=True)[:10]
        yield_variance = defaultdict(float)
        for batch in db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id.in_([menu.id for menu in menus])).all():
            entry = db.query(YieldEntry).filter(YieldEntry.production_batch_id == batch.id).first()
            if entry is not None:
                yield_variance[batch.dish_id] += float(entry.variance or 0.0)

        dish_names = {}
        for dish_id, qty in dish_demand.items():
            dish = db.query(Dish).filter(Dish.id == dish_id).first()
            dish_names[dish.name if dish else f"Dish {dish_id}"] = qty

        return {
            "available": True,
            "week_start": start_date.isoformat(),
            "week_end": end_date.isoformat(),
            "orders_by_day": dict(daily_orders),
            "orders_by_service": dict(service_orders),
            "dish_demand": dish_names,
            "production_quantity": production_quantity,
            "actual_yield": actual_yield,
            "waste": waste_total,
            "shortages": shortage_total,
            "inventory_consumption": dict(ingredient_totals),
            "service_reconciliation_completion": {"reconciled": reconciled, "total_services": total_services},
            "top_consumed_ingredients": [{"ingredient": name, "quantity": qty} for name, qty in top_ingredients],
            "dishes_with_highest_yield_variance": [
                {"dish_id": dish_id, "variance": variance} for dish_id, variance in sorted(yield_variance.items(), key=lambda item: abs(item[1]), reverse=True)[:5]
            ],
        }
