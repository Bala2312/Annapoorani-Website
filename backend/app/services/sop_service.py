from collections import defaultdict

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.dish import Dish, DishComponent
from app.models.ingredient import Ingredient
from app.models.recipe import RecipeSOP


class SOPService:
    """Service layer for menu composition and recipe logic."""

    @staticmethod
    def list_dishes(db: Session):
        return db.query(Dish).order_by(Dish.name.asc()).all()

    @staticmethod
    def expand_dish_requirements(
        db: Session,
        dish_id: int,
        order_quantity: float = 1.0,
        version_number: int | None = None,
        seen: set[int] | None = None,
    ) -> dict[int, float]:
        if seen is None:
            seen = set()
        if dish_id in seen:
            raise ValueError(f"Circular combo definition detected while resolving dish {dish_id}.")

        next_seen = set(seen)
        next_seen.add(dish_id)
        aggregated: dict[int, float] = defaultdict(float)

        recipe_query = db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish_id)
        if version_number is not None:
            recipe_query = recipe_query.filter(RecipeSOP.version_number == version_number)
        else:
            latest_version = db.query(func.max(RecipeSOP.version_number)).filter(RecipeSOP.dish_id == dish_id).scalar()
            if latest_version is not None:
                recipe_query = recipe_query.filter(RecipeSOP.version_number == latest_version)

        for row in recipe_query.all():
            required = float(row.quantity_per_base_unit) * float(row.base_unit_count or 1) * float(order_quantity)
            aggregated[row.ingredient_id] += required

        components = db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).all()
        for component in components:
            component_qty = float(component.quantity_per_unit) * float(order_quantity)
            child_totals = SOPService.expand_dish_requirements(
                db,
                component.component_dish_id,
                component_qty,
                version_number=version_number,
                seen=next_seen,
            )
            for ingredient_id, quantity in child_totals.items():
                aggregated[ingredient_id] += quantity

        return dict(aggregated)

    @staticmethod
    def expand_bom(db: Session, dish_id: int, order_quantity: float = 1.0, version_number: int | None = None):
        ingredient_totals = SOPService.expand_dish_requirements(db, dish_id, order_quantity, version_number=version_number)
        rows = []
        for ingredient_id, required in sorted(ingredient_totals.items(), key=lambda item: item[1], reverse=True):
            ingredient = db.query(Ingredient).filter(Ingredient.id == ingredient_id).first()
            rows.append(
                {
                    "ingredient_id": ingredient_id,
                    "ingredient_code": ingredient.code if ingredient else "UNKNOWN",
                    "ingredient_name": ingredient.name if ingredient else "Unknown ingredient",
                    "unit": ingredient.unit if ingredient else "",
                    "required_quantity": round(required, 4),
                }
            )
        return {"dish_id": dish_id, "order_quantity": order_quantity, "ingredients": rows}
