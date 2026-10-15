from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.models.dish import Dish, DishComponent
from app.models.recipe import RecipeSOP
from app.services.sop_service import SOPService

router = APIRouter()


class DishCreateRequest(BaseModel):
    code: str
    name: str
    description: str = ""
    is_combo: bool = False
    ingredient_rows: list[dict] = []  # Each dict: {ingredient_id: int, quantity: float, unit: str}


class DishUpdateRequest(BaseModel):
    code: str
    name: str
    description: str = ""
    is_combo: bool = False
    ingredient_rows: list[dict] = []  # Each dict: {ingredient_id: int, quantity: float, unit: str}


@router.get("/dishes")
def list_dishes(db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dishes = SOPService.list_dishes(db)
    return {"dishes": [{"id": dish.id, "code": dish.code, "name": dish.name, "is_combo": dish.is_combo} for dish in dishes]}


@router.get("/dish/{dish_id}")
def get_dish(dish_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")

    # Get the ingredient rows or component rows based on is_combo
    if dish.is_combo:
        # For combo dish, we get the component dishes (DishComponent)
        components = db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).all()
        ingredient_rows = [
            {
                "ingredient_id": comp.component_dish_id,
                "quantity": comp.quantity_per_unit,
                "unit": ""  # Unit is not applicable for component dishes, but we keep the structure for frontend
            }
            for comp in components
        ]
    else:
        # For base dish, we get the ingredients (RecipeSOP)
        recipes = db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish_id).all()
        ingredient_rows = [
            {
                "ingredient_id": rec.ingredient_id,
                "quantity": rec.quantity_per_base_unit,
                "unit": ""  # Unit is stored in the Ingredient table, but we don't have it here; we'll fetch if needed or leave empty
            }
            for rec in recipes
        ]

    return {
        "id": dish.id,
        "code": dish.code,
        "name": dish.name,
        "description": dish.description,
        "is_combo": dish.is_combo,
        "ingredient_rows": ingredient_rows
    }


@router.post("/dish")
def create_dish(payload: DishCreateRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    if db.query(Dish).filter((Dish.code == payload.code) | (Dish.name == payload.name)).first():
        raise HTTPException(status_code=400, detail="Dish with that code or name already exists")

    dish = Dish(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        is_combo=payload.is_combo,
        is_active=True,
    )
    db.add(dish)
    db.flush()  # To get the dish.id

    if dish.is_combo:
        # Store as component dishes (DishComponent)
        for row in payload.ingredient_rows:
            component = DishComponent(
                parent_dish_id=dish.id,
                component_dish_id=row["ingredient_id"],
                quantity_per_unit=row["quantity"]
            )
            db.add(component)
    else:
        # Store as ingredients (RecipeSOP)
        for row in payload.ingredient_rows:
            recipe = RecipeSOP(
                dish_id=dish.id,
                ingredient_id=row["ingredient_id"],
                quantity_per_base_unit=row["quantity"],
                base_unit_count=1  # Assuming 1, as the frontend does not provide base_unit_count
            )
            db.add(recipe)

    db.commit()
    db.refresh(dish)
    return {"message": "Dish created", "dish_id": dish.id, "code": dish.code, "name": dish.name}


@router.put("/dish/{dish_id}")
def update_dish(dish_id: int, payload: DishUpdateRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")
    existing = db.query(Dish).filter(
        (Dish.code == payload.code) | (Dish.name == payload.name),
        Dish.id != dish_id
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Dish with that code or name already exists")

    # Update the dish fields
    dish.code = payload.code
    dish.name = payload.name
    dish.description = payload.description
    dish.is_combo = payload.is_combo

    # Remove existing rows
    if dish.is_combo:
        db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).delete()
    else:
        db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish_id).delete()

    # Add new rows
    if dish.is_combo:
        # Store as component dishes (DishComponent)
        for row in payload.ingredient_rows:
            component = DishComponent(
                parent_dish_id=dish.id,
                component_dish_id=row["ingredient_id"],
                quantity_per_unit=row["quantity"]
            )
            db.add(component)
    else:
        # Store as ingredients (RecipeSOP)
        for row in payload.ingredient_rows:
            recipe = RecipeSOP(
                dish_id=dish.id,
                ingredient_id=row["ingredient_id"],
                quantity_per_base_unit=row["quantity"],
                base_unit_count=1  # Assuming 1, as the frontend does not provide base_unit_count
            )
            db.add(recipe)

    db.commit()
    db.refresh(dish)
    return {"message": "Dish updated", "dish_id": dish.id, "code": dish.code, "name": dish.name}