from datetime import date

from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.menu import DailyMenu, DailyMenuItem


class MenuService:
    """Service layer for daily menu setup."""

    @staticmethod
    def get_menu_for_service(db: Session, meal_service: str = "lunch", service_date: date | None = None):
        target_date = service_date or date.today()
        menu = db.query(DailyMenu).filter(DailyMenu.service_date == target_date, DailyMenu.meal_service == meal_service).first()
        if menu is None:
            dishes = db.query(Dish).filter(Dish.is_active == True).all()
            if not dishes:
                default_dishes = [
                    Dish(code="CHICKEN_BIRYANI", name="Chicken Biryani", description="Signature biryani"),
                    Dish(code="CURRY_GRAVY", name="Paneer Curry", description="Chef special curry"),
                ]
                db.add_all(default_dishes)
                db.commit()
                dishes = db.query(Dish).filter(Dish.is_active == True).all()

            menu = DailyMenu(service_date=target_date, meal_service=meal_service, status="published")
            db.add(menu)
            db.flush()
            for index, dish in enumerate(dishes[:2], start=1):
                db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=index))
            db.commit()
        elif menu.status == "locked":
            raise ValueError("Locked menus cannot be changed.")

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
                "menu_id": item.daily_menu_id,
                "service_date": menu.service_date.isoformat(),
                "meal_service": menu.meal_service,
                "status": menu.status,
            }
            for item in items
        ]

    @staticmethod
    def save_menu(db: Session, menu_items, meal_service: str = "lunch", service_date: date | None = None):
        if not menu_items:
            return {"message": "No menu items provided", "count": 0}

        target_date = service_date or date.today()
        menu = db.query(DailyMenu).filter(DailyMenu.service_date == target_date, DailyMenu.meal_service == meal_service).first()
        if menu is None:
            menu = DailyMenu(service_date=target_date, meal_service=meal_service, status="published")
            db.add(menu)
            db.flush()
        menu.status = "published"

        db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id).delete()

        seen_dish_ids = set()
        for index, item in enumerate(menu_items):
            if isinstance(item, dict):
                dish_id = item.get("dish_id") if item.get("dish_id") is not None else item.get("id")
            elif hasattr(item, "dish_id"):
                dish_id = item.dish_id
            elif hasattr(item, "id"):
                dish_id = item.id
            else:
                dish_id = item

            if dish_id in (None, ""):
                continue
            try:
                dish_id = int(dish_id)
            except (ValueError, TypeError):
                continue  # Skip non-integer IDs

            # Validate that the dish exists and is active
            dish = db.query(Dish).filter(Dish.id == dish_id, Dish.is_active == True).first()
            if not dish:
                continue  # Skip invalid or inactive dishes

            if dish_id in seen_dish_ids:
                continue
            seen_dish_ids.add(dish_id)
            db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish_id, display_order=index + 1))

        db.commit()
        return {"message": "Menu saved", "count": len(seen_dish_ids), "menu_id": menu.id, "service_date": target_date.isoformat(), "meal_service": meal_service}
