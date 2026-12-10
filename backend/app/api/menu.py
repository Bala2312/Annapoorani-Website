from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.menu_service import MenuService

router = APIRouter()


class OpenMenuRequest(BaseModel):
    dish_ids: list[int] = Field(min_length=1)
    meal_service: str = "lunch"
    service_date: date | None = None


@router.get("/today")
def menu_for_today(db: Session = Depends(get_db)):
    return {"menu": MenuService.get_menu_for_service(db)}


@router.post("/open")
def open_menu(payload: OpenMenuRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    try:
        return MenuService.open_menu(db, payload.dish_ids, payload.meal_service, payload.service_date)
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
