from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.order_service import OrderService
from backend.app.services.production_service import ProductionService

router = APIRouter()


class OrderCreateRequest(BaseModel):
    daily_menu_id: int
    user_id: int
    dish_id: int
    quantity: int = Field(default=1, ge=1)
    customer_name: str = ""
    notes: str = ""


class OrderItemRequest(BaseModel):
    dish_id: int
    quantity: int = Field(default=1, ge=1)
    notes: str = ""


class LockRequest(BaseModel):
    daily_menu_id: int


@router.get("/service/{daily_menu_id}")
def service_orders(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    return {"orders": OrderService.list_service_orders(db, daily_menu_id)}


@router.post("")
def create_order(payload: OrderCreateRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        order = OrderService.create_order(
            db,
            daily_menu_id=payload.daily_menu_id,
            user_id=payload.user_id,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            customer_name=payload.customer_name,
            notes=payload.notes,
        )
        return {"message": "Order created", "order_id": order.id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{order_id}/items")
def add_order_item(order_id: int, payload: OrderItemRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        item = OrderService.add_order_item(db, order_id, payload.dish_id, payload.quantity, payload.notes)
        return {"message": "Order item added", "item_id": item.id, "quantity": item.quantity}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{order_id}/lock")
def lock_order(order_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        order = OrderService.lock_order(db, order_id)
        return {"message": "Order locked", "order_id": order.id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/lock")
def lock_orders(payload: LockRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        result = ProductionService.lock_and_allocate_service(db, payload.daily_menu_id)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    order = OrderService.get_order(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"id": order.id, "status": order.status, "customer_name": order.customer_name, "items": [
        {"id": item.id, "dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes}
        for item in order.items
    ]}
