"""Put the sample dishes on the LIVE menu for a while, or take them off again.

    .venv\\Scripts\\python.exe scripts\\seed_live_samples.py            # add + open menus
    .venv\\Scripts\\python.exe scripts\\seed_live_samples.py --days 30  # open 30 days ahead
    .venv\\Scripts\\python.exe scripts\\seed_live_samples.py --remove   # take samples off

Uses DATABASE_URL from .env (never printed). Safe to run more than once: dishes
are found by their SAMPLE-* code and only created when missing. Each one gets a
one-line recipe (a "Sample rice" ingredient) because a dish needs a recipe
before a menu can open. Menus are per day, so it opens the lunch menu for today
and the next --days days with the app's own MenuService.

--remove takes the samples off every menu that has no orders, then deletes the
sample dishes, recipes and ingredient; a dish that is already on an order is
only hidden (made inactive), so order history stays intact.
"""
import argparse
import os
import re
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# Import the app the way the live Worker does at deploy time: with the live
# site's non-secret settings and without the server start-up checks (this is
# not a server). The database comes only from DATABASE_URL in .env.
from worker_settings import WORKER_VARS  # noqa: E402

os.environ.update(WORKER_VARS)
os.environ["CLOUDFLARE_WORKERS"] = "true"
os.environ["WORKER_SNAPSHOT"] = "1"

DATABASE_URL = (dotenv_values(ROOT / ".env").get("DATABASE_URL") or "").strip()
if not DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
    sys.exit("No PostgreSQL DATABASE_URL found in .env.")
DATABASE_URL = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", DATABASE_URL)

from app.core.business_time import business_service_date  # noqa: E402
from app.db.base import Base  # noqa: E402,F401  (registers every model)
from app.models.dish import Dish  # noqa: E402
from app.models.ingredient import Ingredient  # noqa: E402
from app.models.menu import DailyMenu, DailyMenuItem  # noqa: E402
from app.models.order import Order, OrderItem  # noqa: E402
from app.models.recipe import RecipeSOP  # noqa: E402
from app.services.menu_service import MenuService  # noqa: E402

PHOTOS = "/assets/images/dishes/"
SAMPLES = [
    # code, name, label, description, price, photo
    ("SAMPLE-IDLI", "Idli", "Breakfast", "Soft, fluffy rice-lentil cakes with fresh chutney and sambar.", 40, PHOTOS + "IDLI.jpg"),
    ("SAMPLE-DOSA", "Dosa", "Classic", "Golden, crisp crepe with chutney and sambar.", 60, PHOTOS + "DOSA.webp"),
    ("SAMPLE-PONGAL", "Pongal", "Comfort", "Rice and lentils with pepper, cumin and ghee.", 55, PHOTOS + "PONGAL.jpg"),
    ("SAMPLE-PAROTTA", "Parotta", "Flaky", "Layered, flaky flatbread with salna.", 50, PHOTOS + "PAROTTA.jpg"),
    ("SAMPLE-LEMON-RICE", "Lemon Rice", "Lunch", "Tangy tempered rice with peanuts and curry leaves.", 70, ""),
]
INGREDIENT_CODE = "SAMPLE-RICE"
MEAL = "lunch"


def add(db, days: int) -> None:
    rice = db.query(Ingredient).filter(Ingredient.code == INGREDIENT_CODE).first()
    if rice is None:
        rice = Ingredient(code=INGREDIENT_CODE, name="Sample rice", unit="kg", category="grain")
        db.add(rice)
        db.flush()
    prices = {}
    for code, name, label, description, price, photo in SAMPLES:
        dish = db.query(Dish).filter(Dish.code == code).first()
        if dish is None:
            if db.query(Dish).filter(Dish.name == name).first() is not None:
                print(f"Skipped {name}: a real dish with that name already exists.")
                continue
            dish = Dish(code=code, name=name, description=description, menu_label=label,
                        image_url=photo, is_combo=False, is_active=True)
            db.add(dish)
            db.flush()
            print(f"Added {name} (Rs {price}).")
        else:
            dish.is_active = True
        if not db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish.id).first():
            db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id, quantity_per_base_unit=0.1,
                             base_unit_count=1, notes="sample"))
        prices[dish.id] = Decimal(price)
    db.commit()

    today = business_service_date()
    for offset in range(days + 1):
        day = today + timedelta(days=offset)
        menu = db.query(DailyMenu).filter(DailyMenu.service_date == day, DailyMenu.meal_service == MEAL).first()
        dish_ids = list(prices)
        day_prices = dict(prices)
        if menu is not None:
            # Keep any real dishes already on that day's menu.
            for item in db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id).order_by(DailyMenuItem.display_order):
                if item.dish_id not in day_prices:
                    dish_ids.append(item.dish_id)
                    day_prices[item.dish_id] = item.unit_price
        try:
            MenuService.open_menu(db, dish_ids, MEAL, day, day_prices)
            print(f"Menu open for {day.isoformat()}.")
        except ValueError as error:
            db.rollback()
            print(f"Left {day.isoformat()} as it was: {error}")


def remove(db) -> None:
    dishes = db.query(Dish).filter(Dish.code.like("SAMPLE-%")).all()
    ids = [dish.id for dish in dishes]
    if not ids:
        print("No sample dishes found.")
        return
    for menu in db.query(DailyMenu).all():
        if db.query(Order.id).filter(Order.daily_menu_id == menu.id).first() is not None:
            continue
        db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id,
                                       DailyMenuItem.dish_id.in_(ids)).delete(synchronize_session=False)
        if not db.query(DailyMenuItem).filter(DailyMenuItem.daily_menu_id == menu.id).first():
            db.delete(menu)
    db.flush()
    for dish in dishes:
        ordered = db.query(OrderItem.id).filter(OrderItem.dish_id == dish.id).first() is not None
        on_menu = db.query(DailyMenuItem.id).filter(DailyMenuItem.dish_id == dish.id).first() is not None
        if ordered or on_menu:
            dish.is_active = False
            print(f"Hid {dish.name} (it is on past orders).")
        else:
            db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish.id).delete(synchronize_session=False)
            db.delete(dish)
            print(f"Deleted {dish.name}.")
    db.flush()
    rice = db.query(Ingredient).filter(Ingredient.code == INGREDIENT_CODE).first()
    if rice is not None and not db.query(RecipeSOP.id).filter(RecipeSOP.ingredient_id == rice.id).first():
        db.delete(rice)
    db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=14, help="also open the menu this many days ahead (default 14)")
    parser.add_argument("--remove", action="store_true", help="take the sample dishes off the site")
    args = parser.parse_args()
    db = sessionmaker(bind=create_engine(DATABASE_URL, pool_pre_ping=True))()
    try:
        remove(db) if args.remove else add(db, max(0, args.days))
    finally:
        db.close()


if __name__ == "__main__":
    main()
