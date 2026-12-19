from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.menu_service import MenuService
from app.models.order import Order

router = APIRouter()
from app.models.menu import DailyMenu, DailyMenuItem


class DishPriceRequest(BaseModel):
    unit_price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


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


@router.get("/top")
def top_dishes(db: Session = Depends(get_db)):
    """Most-ordered dishes over the last 30 days (public; cached briefly at the edge)."""
    from datetime import datetime, timedelta

    from sqlalchemy import func

    from app.models.dish import Dish
    from app.models.order import OrderItem

    since = datetime.utcnow() - timedelta(days=30)
    rows = (
        db.query(OrderItem.dish_id, Dish.name, func.sum(OrderItem.quantity).label("qty"))
        .join(Order, Order.id == OrderItem.order_id)
        .join(Dish, Dish.id == OrderItem.dish_id)
        .filter(Order.placed_at >= since, Order.status != "cancelled")
        .group_by(OrderItem.dish_id, Dish.name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(8)
        .all()
    )
    return {"top": [{"dish_id": row.dish_id, "dish_name": row.name, "ordered": int(row.qty or 0)} for row in rows]}


@router.post("/open")
def open_menu(payload: OpenMenuRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    try:
        dish_ids, prices = payload.selected_items()
        return MenuService.open_menu(db, dish_ids, payload.meal_service, payload.service_date, prices)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/dish/{dish_id}/price")
def update_dish_menu_price(
    dish_id: int,
    payload: DishPriceRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("menu")),
):
    menu = db.query(DailyMenu).filter(DailyMenu.status == "published").order_by(DailyMenu.service_date.desc()).first()
    if menu is None:
        raise HTTPException(status_code=409, detail="Open or publish a menu before updating a dish price.")
    item = db.query(DailyMenuItem).filter(
        DailyMenuItem.daily_menu_id == menu.id,
        DailyMenuItem.dish_id == dish_id,
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Dish is not on the active menu.")
    item.unit_price = payload.unit_price.quantize(__import__("decimal").Decimal("0.01"))
    db.commit()
    db.refresh(item)
    return {"status": "saved", "dish_id": dish_id, "unit_price": float(item.unit_price)}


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
