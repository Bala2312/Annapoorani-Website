from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.menu_service import MenuService

router = APIRouter()


class MenuItemPriceInput(BaseModel):
    dish_id: int = Field(gt=0)
    unit_price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class OpenMenuRequest(BaseModel):
    dish_ids: list[int] = Field(default_factory=list)
    menu_items: list[MenuItemPriceInput] | None = None
    meal_service: str = "lunch"
    service_date: date | None = None

    def selected_items(self):
        if self.menu_items is not None:
            if not self.menu_items:
                raise ValueError("Select at least one dish before opening the service.")
            if len({item.dish_id for item in self.menu_items}) != len(self.menu_items):
                raise ValueError("A dish can only be selected once.")
            return (
                [item.dish_id for item in self.menu_items],
                {item.dish_id: item.unit_price for item in self.menu_items},
            )
        return self.dish_ids, None


@router.get("/today")
def menu_for_today(db: Session = Depends(get_db)):
    return {"menu": MenuService.get_menu_for_service(db)}


@router.post("/open")
def open_menu(payload: OpenMenuRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    try:
        dish_ids, prices = payload.selected_items()
        return MenuService.open_menu(db, dish_ids, payload.meal_service, payload.service_date, prices)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/save")
async def save_menu(request: Request, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    body = await request.json()
    if isinstance(body, dict):
        menu_items = body.get("menu_items", body.get("dish_ids", []))
        meal_service = body.get("meal_service", "lunch")
        service_date = body.get("service_date")
    else:
        menu_items, meal_service, service_date = body, "lunch", None
    try:
        parsed_date = date.fromisoformat(service_date) if service_date else None
        return MenuService.save_menu(db, menu_items, meal_service, parsed_date)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
