from datetime import date

from backend.app.db.base import Base
from backend.app.db.database import SessionLocal, engine
from backend.app.models.dish import Dish, DishComponent
from backend.app.models.ingredient import Ingredient
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.models.recipe import RecipeSOP
from backend.app.services.production_service import ProductionService
from backend.app.services.sop_service import SOPService

Base.metadata.create_all(bind=engine)
db = SessionLocal()
for model in [DishComponent, RecipeSOP, Dish, Ingredient, DailyMenuItem, DailyMenu]:
    try:
        db.query(model).delete()
    except Exception as exc:
        print('delete failed', model, exc)
db.commit()

base = Dish(code='BASE', name='Base', description='base', is_combo=False, is_active=True)
child = Dish(code='CHILD', name='Child', description='child', is_combo=False, is_active=True)
combo = Dish(code='COMBO', name='Combo', description='combo', is_combo=True, is_active=True)
tomato = Ingredient(code='TOMATO', name='Tomato', unit='kg', category='vegetable', current_stock=10, reorder_threshold=2)
onion = Ingredient(code='ONION', name='Onion', unit='kg', category='vegetable', current_stock=10, reorder_threshold=2)
db.add_all([base, child, combo, tomato, onion])
db.flush()
db.add_all([
    RecipeSOP(dish_id=base.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
    RecipeSOP(dish_id=child.id, ingredient_id=onion.id, quantity_per_base_unit=0.5, base_unit_count=1, version_number=1),
    DishComponent(parent_dish_id=combo.id, component_dish_id=base.id, quantity_per_unit=1.0),
    DishComponent(parent_dish_id=combo.id, component_dish_id=child.id, quantity_per_unit=1.0),
])
db.commit()
print('combo-expansion', SOPService.expand_dish_requirements(db, combo.id, 2.0))

menu = DailyMenu(service_date=date.today(), meal_service='lunch', status='draft')
db.add(menu); db.flush(); db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=combo.id, display_order=1)); db.commit()
print('agg', ProductionService.aggregate_requirements_for_service(db, menu.id))

no_stock = Ingredient(code='STOCK', name='Stock', unit='kg', category='vegetable', current_stock=0.5, reorder_threshold=0.25)
db.add(no_stock); db.flush(); dish2 = Dish(code='D2', name='D2', description='d2', is_combo=False, is_active=True); db.add(dish2); db.flush(); db.add(RecipeSOP(dish_id=dish2.id, ingredient_id=no_stock.id, quantity_per_base_unit=1.5, base_unit_count=1, version_number=1)); menu2 = DailyMenu(service_date=date.today(), meal_service='dinner', status='draft'); db.add(menu2); db.flush(); db.add(DailyMenuItem(daily_menu_id=menu2.id, dish_id=dish2.id, display_order=1)); db.commit(); print('agg2', ProductionService.aggregate_requirements_for_service(db, menu2.id)); print('alloc', ProductionService.allocate_inventory_for_service(db, menu2.id));
from backend.app.models.notification import Notification
print('notification count', db.query(Notification).count())
