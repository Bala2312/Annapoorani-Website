from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.api.auth import normalize_mobile_number
from app.core.config import PUBLIC_ORDERING_ENABLED, PUBLIC_ORDER_RATE_LIMIT, PUBLIC_ORDER_RATE_WINDOW_SECONDS
from app.core.rate_limit import RateLimitBackendUnavailable, RateLimiter, create_rate_limiter
from app.services.order_service import OrderService
from app.services.production_service import ProductionService

router = APIRouter()
public_order_limiter: RateLimiter = create_rate_limiter(
    PUBLIC_ORDER_RATE_LIMIT,
    PUBLIC_ORDER_RATE_WINDOW_SECONDS,
    "public-order",
)


class OrderItemInput(BaseModel):
    dish_id: int
    quantity: int = Field(default=1, ge=1)
    notes: str = ""


class OrderCreateRequest(BaseModel):
    daily_menu_id: int
    user_id: Optional[int] = None
    customer_name: str = ""
    notes: str = ""
    # New format: items array
    items: List[OrderItemInput] = Field(default_factory=list)
    # Backward compatibility: single item fields
    dish_id: Optional[int] = None
    quantity: int = 1


class PublicOrderCreateRequest(BaseModel):
    daily_menu_id: int
    customer_name: str = Field(..., min_length=2, max_length=150)
    customer_phone: str = Field(..., min_length=8, max_length=30)
    notes: str = Field(default="", max_length=255)
    website_url: str = Field(default="", max_length=255)
    items: List[OrderItemInput] = Field(min_length=1)


class OrderItemRequest(BaseModel):
    dish_id: int
    quantity: int = Field(default=1, ge=1)
    notes: str = ""


class LockRequest(BaseModel):
    daily_menu_id: int


@router.get("/service/{daily_menu_id}")
def service_orders(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    return {"orders": OrderService.list_service_orders(db, daily_menu_id)}


@router.post("/predict")
def predict_ingredients(payload: LockRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        return ProductionService.predict_ingredient_requirements(db, payload.daily_menu_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("")
def create_order(payload: OrderCreateRequest, db: Session = Depends(get_db), current_user=Depends(get_current_user), _: object = Depends(require_permission("orders"))):
    try:
        # If items provided, use multi-item create; otherwise fall back to single item for backward compat
        if payload.items and len(payload.items) > 0:
            order = OrderService.create_order_with_items(
                db,
                daily_menu_id=payload.daily_menu_id,
                user_id=current_user.id,
                customer_name=payload.customer_name,
                notes=payload.notes,
                items=[{"dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes} for item in payload.items]
            )
        else:
            # Backward compatibility - requires dish_id and quantity in request
            if payload.dish_id is None:
                raise ValueError("Either items array or dish_id must be provided")
            order = OrderService.create_order(
                db,
                daily_menu_id=payload.daily_menu_id,
                user_id=current_user.id,
                dish_id=payload.dish_id,
                quantity=payload.quantity,
                customer_name=payload.customer_name,
                notes=payload.notes,
            )
        return {"message": "Order created", "order_id": order.id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/public")
def create_public_order(payload: PublicOrderCreateRequest, request: Request, db: Session = Depends(get_db)):
    if not PUBLIC_ORDERING_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Public ordering is disabled until business pricing and confirmation settings are configured.",
        )
    client_ip = request.client.host if request.client else "unknown"
    try:
        retry_after = public_order_limiter.check(client_ip)
    except RateLimitBackendUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Order submission is temporarily unavailable.",
        ) from exc
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many order attempts. Please wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )
    if payload.website_url.strip():
        raise HTTPException(status_code=422, detail="Invalid order submission.")

    customer_name = payload.customer_name.strip()
    if len(customer_name) < 2:
        raise HTTPException(status_code=422, detail="A valid customer name is required.")
    customer_phone = normalize_mobile_number(payload.customer_phone)
    if not customer_phone:
        raise HTTPException(status_code=422, detail="A valid mobile number is required.")
    try:
        order = OrderService.create_order_with_items(
            db,
            daily_menu_id=payload.daily_menu_id,
            user_id=None,
            customer_name=customer_name,
            customer_phone=customer_phone,
            notes=payload.notes.strip(),
            items=[
                {"dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes}
                for item in payload.items
            ],
            require_price=True,
        )
        return {"message": "Order created", "order_id": order.id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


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


@router.post("/unlock")
def unlock_orders(payload: LockRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    try:
        result = OrderService.unlock_service_orders(db, payload.daily_menu_id)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    order = OrderService.get_order(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"id": order.id, "status": order.status, "customer_name": order.customer_name, "items": [
        {
            "id": item.id,
            "dish_id": item.dish_id,
            "quantity": item.quantity,
            "unit_price": float(item.unit_price) if item.unit_price is not None else None,
            "notes": item.notes,
        }
        for item in order.items
    ], **OrderService._order_totals(order.items)}
