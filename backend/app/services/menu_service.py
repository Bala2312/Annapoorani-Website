from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.business_time import business_service_date
from app.models.dish import Dish
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order
from app.services.sop_service import SOPService


class MenuService:
    """Service layer for daily menu setup."""

    @staticmethod
    def get_menu_for_service(db: Session, meal_service: str = "lunch", service_date: date | None = None):
        target_date = service_date or business_service_date()
        menu = db.query(DailyMenu).filter(DailyMenu.service_date == target_date, DailyMenu.meal_service == meal_service).first()
        if menu is None:
            return []

        items = (
            db.query(DailyMenuItem)
            .filter(DailyMenuItem.daily_menu_id == menu.id)
            .order_by(DailyMenuItem.display_order.asc())
            .all()
        )

        return [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "dish_description": item.dish.description,
                "menu_label": item.dish.menu_label,
                "image_url": item.dish.image_url,
                "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                "menu_id": item.daily_menu_id,
                "service_date": menu.service_date.isoformat(),
                "meal_service": menu.meal_service,
                "status": menu.status,
            }
            for item in items
        ]

    @staticmethod
    def open_menu(
        db: Session,
        dish_ids: list[int],
        meal_service: str = "lunch",
        service_date: date | None = None,
        prices_by_dish: dict[int, Decimal] | None = None,
    ):
        if not dish_ids:
            raise ValueError("Select at least one dish before opening the service.")
        if len(set(dish_ids)) != len(dish_ids):
            raise ValueError("A dish can only be selected once.")
        target_date = service_date or business_service_date()
        menu = db.query(DailyMenu).filter(DailyMenu.service_date == target_date, DailyMenu.meal_service == meal_service).first()
        existing_items = []
        if menu is not None:
            existing_items = db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id).all()
            if menu.status == "locked":
                raise ValueError("A locked service cannot be reopened or changed.")
        existing_prices = {item.dish_id: item.unit_price for item in existing_items}
        selected_prices = {
            dish_id: Decimal(str(prices_by_dish[dish_id])).quantize(Decimal("0.01"))
            for dish_id in dish_ids
            if prices_by_dish is not None and dish_id in prices_by_dish
        }
        if prices_by_dish is not None and set(selected_prices) != set(dish_ids):
            raise ValueError("Enter a positive price for each selected dish.")

        selected_ids = set(dish_ids)
        if menu is not None and menu.status == "published":
            existing_ids = {item.dish_id for item in existing_items}
            has_orders = db.query(Order.id).filter(Order.daily_menu_id == menu.id).first() is not None
            if has_orders:
                if existing_ids != selected_ids:
                    raise ValueError("The menu cannot be changed after customers have ordered.")
                if prices_by_dish is not None and any(existing_prices.get(dish_id) != selected_prices[dish_id] for dish_id in dish_ids):
                    raise ValueError("Menu prices cannot be changed after customers have ordered.")

        dishes = db.query(Dish).filter(Dish.id.in_(dish_ids), Dish.is_active.is_(True)).all()
        if len(dishes) != len(selected_ids):
            raise ValueError("One or more selected dishes are missing or inactive.")
        for dish in dishes:
            if not SOPService.expand_dish_requirements(db, dish.id):
                raise ValueError(f"Add an SOP with ingredients before opening {dish.name}.")

        if menu is None:
            menu = DailyMenu(service_date=target_date, meal_service=meal_service, status="draft")
            db.add(menu)
            db.flush()

        selected_price_values = {
            dish_id: selected_prices.get(dish_id, existing_prices.get(dish_id))
            for dish_id in dish_ids
        }
        prices_changed = any(existing_prices.get(dish_id) != selected_price_values[dish_id] for dish_id in dish_ids)
        if not (menu.status == "published" and existing_items and {item.dish_id for item in existing_items} == selected_ids and not prices_changed):
            db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id).delete()
            for index, dish_id in enumerate(dish_ids, start=1):
                db.add(DailyMenuItem(
                    daily_menu_id=menu.id,
                    dish_id=dish_id,
                    display_order=index,
                    unit_price=selected_price_values[dish_id],
                ))

        menu.status = "published"

        db.commit()
        return {
            "message": "Service is open for orders.",
            "count": len(selected_ids),
            "menu_id": menu.id,
            "service_date": target_date.isoformat(),
            "meal_service": meal_service,
            "status": menu.status,
        }

    @staticmethod
    def save_menu(db: Session, menu_items, meal_service: str = "lunch", service_date: date | None = None):
        dish_ids = []
        for item in menu_items:
            dish_id = item.get("dish_id", item.get("id")) if isinstance(item, dict) else item
            try:
                dish_ids.append(int(dish_id))
            except (ValueError, TypeError):
                raise ValueError("Menu items must include valid dish IDs.") from None
        return MenuService.open_menu(db, dish_ids, meal_service, service_date)
