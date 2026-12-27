from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.pricing import round_rupees
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu
from app.models.order import Order
from app.models.production import ProductionBatch, StockConsumption
from app.models.yield_log import YieldEntry
from app.services.mandi_price_service import MandiPriceService
from app.services.order_service import OrderService
from app.services.sop_service import SOPService


class EODCostService:
    @staticmethod
    def _orders_gst(orders) -> Decimal:
        """GST actually charged: each order keeps the rate it was billed at."""
        return sum((Decimal(str(OrderService._order_totals(order)["gst"])) for order in orders), Decimal("0"))

    """Calculates order revenue and ingredient costs without inventing missing prices."""

    @staticmethod
    def generate(db: Session, business_date: date, menus: list[DailyMenu]) -> dict:
        orders = [
            order
            for menu in menus
            for order in menu.orders
            if order.status not in {"cancelled", "payment_pending"}
        ]
        revenue = Decimal("0")
        unpriced_items = 0
        order_item_count = 0
        for order in orders:
            for item in order.items:
                order_item_count += int(item.quantity or 0)
                if item.unit_price is None:
                    unpriced_items += 1
                    continue
                revenue += Decimal(str(item.unit_price)) * int(item.quantity)

        revenue = round_rupees(revenue)
        revenue_complete = unpriced_items == 0
        gst = EODCostService._orders_gst(orders) if revenue_complete else None
        if not orders:
            gst = Decimal("0.00")

        ingredient_usage: dict[int, dict] = defaultdict(
            lambda: {
                "quantity_used": 0.0,
                "quantity_wasted": 0.0,
                "quantity_returned": 0.0,
                "sources": set(),
            }
        )
        order_quantities: dict[tuple[int, int], int] = defaultdict(int)
        for order in orders:
            for item in order.items:
                order_quantities[(order.daily_menu_id, item.dish_id)] += int(item.quantity or 0)

        for menu in menus:
            batches = db.query(ProductionBatch).filter(
                ProductionBatch.daily_menu_id == menu.id,
            ).order_by(ProductionBatch.id.asc()).all()
            batches_by_dish: dict[int, list[ProductionBatch]] = defaultdict(list)
            for batch in batches:
                batches_by_dish[batch.dish_id].append(batch)
            dish_ids = set(batches_by_dish)
            dish_ids.update(
                dish_id for (menu_id, dish_id) in order_quantities if menu_id == menu.id
            )
            for dish_id in dish_ids:
                dish_batches = batches_by_dish.get(dish_id, [])
                batches_without_actuals = []
                has_actuals = False
                for batch in dish_batches:
                    consumptions = db.query(StockConsumption).filter(
                        StockConsumption.production_batch_id == batch.id,
                    ).all()
                    yield_recorded = db.query(YieldEntry.id).filter(
                        YieldEntry.production_batch_id == batch.id,
                    ).first() is not None
                    if yield_recorded and consumptions:
                        has_actuals = True
                        for consumption in consumptions:
                            usage = ingredient_usage[consumption.ingredient_id]
                            usage["quantity_used"] += float(consumption.quantity_used or 0.0)
                            usage["quantity_wasted"] += float(consumption.quantity_wasted or 0.0)
                            usage["quantity_returned"] += float(consumption.quantity_returned or 0.0)
                            source = "chef_log_actual" if consumption.usage_source == "measured" else "chef_log_estimate"
                            usage["sources"].add(source)
                    else:
                        batches_without_actuals.append(batch)

                if has_actuals:
                    for batch in batches_without_actuals:
                        planned_quantity = int(round(float(batch.planned_quantity or 0.0)))
                        if planned_quantity > 0:
                            EODCostService._add_sop_usage(
                                db,
                                ingredient_usage,
                                dish_id,
                                planned_quantity,
                                "sop_estimate_from_planned_batch",
                            )
                else:
                    quantity = order_quantities.get((menu.id, dish_id), 0)
                    if quantity <= 0:
                        quantity = sum(
                            int(round(float(batch.planned_quantity or 0.0)))
                            for batch in dish_batches
                        )
                    if quantity > 0:
                        EODCostService._add_sop_usage(
                            db,
                            ingredient_usage,
                            dish_id,
                            quantity,
                            "sop_estimate_from_orders",
                        )

        ingredients: list[Ingredient] = []
        if ingredient_usage:
            ingredients = db.query(Ingredient).filter(
                Ingredient.id.in_(ingredient_usage.keys()),
            ).all()
        ingredient_by_id = {ingredient.id: ingredient for ingredient in ingredients}

        ingredient_details = []
        known_cost = Decimal("0")
        missing_cost_ingredients = []
        reporting_dates = set()
        usage_sources = set()
        for ingredient_id, usage in sorted(ingredient_usage.items()):
            ingredient = ingredient_by_id.get(ingredient_id)
            if ingredient is None:
                missing_cost_ingredients.append(f"Ingredient {ingredient_id} (not in stock master)")
                continue
            quantity = float(usage["quantity_used"] + usage["quantity_wasted"])
            market_cost = MandiPriceService.ingredient_market_cost(
                db,
                ingredient.name,
                ingredient.market_commodity,
                ingredient.unit,
                quantity,
                business_date,
            )
            source_names = sorted(usage["sources"])
            usage_source = source_names[0] if len(source_names) == 1 else "mixed"
            usage_sources.update(source_names)
            if market_cost.get("reporting_date"):
                reporting_dates.add(market_cost["reporting_date"])
            if market_cost["available"]:
                known_cost += Decimal(str(market_cost["cost"]))
            else:
                missing_cost_ingredients.append(ingredient.name)

            ingredient_details.append({
                "ingredient_id": ingredient.id,
                "ingredient_name": ingredient.name,
                "market_commodity": market_cost.get("market_commodity", ingredient.market_commodity or ingredient.name),
                "quantity_used": round(usage["quantity_used"], 4),
                "quantity_wasted": round(usage["quantity_wasted"], 4),
                "quantity_returned": round(usage["quantity_returned"], 4),
                "quantity_costed": round(quantity, 4),
                "unit": ingredient.unit,
                "usage_source": usage_source,
                "market_price_available": bool(market_cost["available"]),
                "price_per_kg": market_cost.get("average_price_per_kg"),
                "market_count": market_cost.get("market_count", 0),
                "price_reporting_date": market_cost.get("reporting_date"),
                "ingredient_cost": market_cost.get("cost"),
                "cost_note": market_cost.get("reason", ""),
            })

        market_cost_complete = not missing_cost_ingredients
        if orders and not ingredient_usage:
            missing_cost_ingredients.append("SOP ingredient requirements unavailable for ordered dishes")
            market_cost_complete = False
        elif not ingredient_usage:
            market_cost_complete = True
        known_cost = round_rupees(known_cost)
        total_cost = known_cost if market_cost_complete else None
        rough_profit_loss = revenue - total_cost if revenue_complete and total_cost is not None else None
        cost_complete = revenue_complete and market_cost_complete
        if len(usage_sources) == 1:
            usage_source_summary = next(iter(usage_sources))
        elif usage_sources:
            usage_source_summary = "mixed"
        else:
            usage_source_summary = "no_ingredient_usage"

        return {
            "business_date": business_date.isoformat(),
            "currency": "INR",
            "orders_count": len(orders),
            "order_item_count": order_item_count,
            "revenue_subtotal_excluding_gst": float(revenue) if revenue_complete else None,
            "known_revenue_subtotal": float(revenue),
            "unpriced_order_item_count": unpriced_items,
            "revenue_complete": revenue_complete,
            "gst_rate_percent": float((gst / revenue * 100).quantize(Decimal("0.01"))) if gst is not None and revenue else None,
            "gst_amount": float(gst) if gst is not None else None,
            "customer_total_including_gst": float(revenue + gst) if gst is not None else None,
            "ingredient_market_cost": float(total_cost) if total_cost is not None else None,
            "known_ingredient_market_cost": float(known_cost),
            "market_cost_complete": market_cost_complete,
            "missing_market_price_ingredients": sorted(set(missing_cost_ingredients)),
            "rough_profit_or_loss_excluding_gst": float(rough_profit_loss) if rough_profit_loss is not None else None,
            "cost_complete": cost_complete,
            "profit_label": (
                "rough profit" if rough_profit_loss is not None and rough_profit_loss >= 0
                else "rough loss" if rough_profit_loss is not None
                else "unavailable"
            ),
            "usage_source": usage_source_summary,
            "price_reporting_dates": sorted(reporting_dates),
            "source": "AGMARKNET market modal price, published via data.gov.in / Dharun Mandi API",
            "overhead_excluded_note": (
                "Rough estimate only. Excludes gas, labour, packaging, rent, delivery, and other overheads. "
                "GST is excluded from revenue and is not profit. Costs are incomplete if any ingredient or "
                "order price is missing; missing prices are never estimated."
            ),
            "ingredients": ingredient_details,
        }

    @staticmethod
    def _add_sop_usage(db: Session, totals: dict[int, dict], dish_id: int, quantity: int, source: str) -> None:
        requirements = SOPService.expand_dish_requirements(db, dish_id, float(quantity))
        for ingredient_id, required in requirements.items():
            usage = totals[ingredient_id]
            usage["quantity_used"] += float(required)
            usage["sources"].add(source)
