"""Fill a LOCAL preview database with a few dishes and open today's menu.

Used by run-local.ps1. It refuses to touch anything but SQLite, so it can never
write demo data into Neon or another real database.
"""
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import DATABASE_URL  # noqa: E402

if not DATABASE_URL.startswith("sqlite"):
    sys.exit("seed_demo.py only runs against a local SQLite database.")

from app.db.base import Base  # noqa: E402  (also registers every model)
from app.db.database import SessionLocal, get_engine  # noqa: E402
from app.models.dish import Dish  # noqa: E402
from app.models.ingredient import Ingredient  # noqa: E402
from app.models.recipe import RecipeSOP  # noqa: E402
from app.services.menu_service import MenuService  # noqa: E402

DISHES = [
    ("Idli", "Breakfast", "Soft, fluffy rice-lentil cakes with fresh chutney and sambar.", 40),
    ("Dosa", "Classic", "Golden, crisp crepe with chutney and sambar.", 60),
    ("Pongal", "Comfort", "Rice and lentils with pepper, cumin and ghee.", 55),
    ("Parotta", "Flaky", "Layered, flaky flatbread with salna.", 50),
    ("Lemon Rice", "Lunch", "Tangy tempered rice with peanuts and curry leaves.", 70),
    # Add-ons: menu label "Add-on" shows them as tick-to-add extras at checkout.
    ("Extra Sambar", "Add-on", "A bowl of our tiffin sambar.", 15),
    ("Extra Vada", "Add-on", "One crisp medu vada.", 20),
    ("Filter Coffee", "Add-on", "Strong, frothy South Indian filter coffee.", 25),
]


def _add_missing_sqlite_columns(engine) -> None:
    """create_all() never alters existing tables; add new nullable/defaulted columns."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                default = column.server_default.arg if column.server_default is not None else None
                if not column.nullable and default is None:
                    print(f"Skipping {table.name}.{column.name}: delete local_preview.db to rebuild it.")
                    continue
                column_type = column.type.compile(dialect=engine.dialect)
                clause = f" NOT NULL DEFAULT '{default}'" if default is not None else ""
                connection.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {column_type}{clause}'))
                print(f"Added column {table.name}.{column.name} to the local preview database.")


def main() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    _add_missing_sqlite_columns(engine)
    db = SessionLocal()
    try:
        if db.query(Dish).count():
            print("Demo data already present.")
            return
        rice = Ingredient(code="ING-RICE", name="Rice", unit="kg", category="grain", current_stock=50)
        db.add(rice)
        db.flush()
        prices = {}
        for index, (name, label, description, price) in enumerate(DISHES):
            dish = Dish(code=f"DEMO-{index + 1}", name=name, description=description,
                        menu_label=label, is_combo=False, is_active=True)
            db.add(dish)
            db.flush()
            db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id,
                             quantity_per_base_unit=0.1, base_unit_count=1))
            prices[dish.id] = Decimal(price)
        db.commit()
        MenuService.open_menu(db, list(prices), "lunch", None, prices)
        print(f"Added {len(prices)} demo dishes and opened today's menu.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
