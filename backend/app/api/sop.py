from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.models.dish import Dish
from backend.app.services.sop_service import SOPService

router = APIRouter()


class DishCreateRequest(BaseModel):
    code: str
    name: str
    description: str = ""
    is_combo: bool = False


@router.get("/dishes")
def list_dishes(db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dishes = SOPService.list_dishes(db)
    return {"dishes": [{"id": dish.id, "code": dish.code, "name": dish.name, "is_combo": dish.is_combo} for dish in dishes]}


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
    db.commit()
    db.refresh(dish)
    return {"message": "Dish created", "dish_id": dish.id, "code": dish.code, "name": dish.name}
