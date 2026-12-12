from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, datetime, timezone

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.api.auth import normalize_mobile_number
from app.core.config import PUBLIC_ORDERING_ENABLED, PUBLIC_ORDER_RATE_LIMIT, PUBLIC_ORDER_RATE_WINDOW_SECONDS
from app.core.rate_limit import RateLimitBackendUnavailable, RateLimiter, create_rate_limiter
from app.services.order_service import OrderService
from app.services.production_service import ProductionService
from app.models.order import Order
import json
from app.models.business_config import BusinessSetting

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
    delivery_address: str = Field(default="", max_length=1000)
    policy_accepted: bool = False


class OrderItemRequest(BaseModel):
    dish_id: int
    quantity: int = Field(default=1, ge=1)
    notes: str = ""


class LockRequest(BaseModel):
    daily_menu_id: int


class CancelRequest(BaseModel):
    reason: str = Field(default="", max_length=255)


class PaymentUpdateRequest(BaseModel):
    payment_status: str = Field(..., pattern=r"^(unpaid|paid|failed|refunded)$")
    payment_provider: str = Field(default="manual", max_length=50)
    payment_reference: str = Field(default="", max_length=150)


class RefundRequest(BaseModel):
    refund_status: str = Field(..., pattern=r"^(none|requested|approved|processed|rejected)$")
    refund_amount: float = Field(default=0, ge=0)
    refund_reason: str = Field(default="", max_length=255)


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
    if not payload.policy_accepted:
        raise HTTPException(status_code=422, detail="Published policies must be accepted before placing an order.")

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
        setting_row = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
        saved = json.loads(setting_row.value) if setting_row else {}
        order.delivery_address = payload.delivery_address.strip()
        order.delivery_fee = float(saved.get("delivery_fee", 0))
        db.commit()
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


@router.get("/mine")
def my_orders(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    orders = db.query(Order).filter(Order.user_id == current_user.id).order_by(Order.placed_at.desc()).all()
    return {
        "orders": [
            {
                "id": order.id,
                "status": order.status,
                "confirmation_status": order.confirmation_status,
                "payment_status": order.payment_status,
                "refund_status": order.refund_status,
                "delivery_fee": float(order.delivery_fee or 0),
                "refund_reason": order.refund_reason,
                "refund_requested_at": order.refund_requested_at.isoformat() if order.refund_requested_at else None,
                "placed_at": order.placed_at.isoformat() if order.placed_at else None,
                "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
                "items": [
                    {
                        "dish_id": item.dish_id,
                        "dish_name": item.dish.name,
                        "quantity": item.quantity,
                        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                    }
                    for item in order.items
                ],
            }
            for order in orders
        ]
    }


@router.get("/sales/ledger")
def sales_ledger(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    orders = db.query(Order).order_by(Order.placed_at.desc()).all()
    order_rows = []
    daily_totals = {}

    for order in orders:
        item_rows = []
        subtotal = 0.0
        for item in order.items:
            unit_price = float(item.unit_price or 0)
            line_total = unit_price * int(item.quantity)
            subtotal += line_total
            item_rows.append({
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price": unit_price,
                "line_total": round(line_total, 2),
                "notes": item.notes,
            })

        gst = round(subtotal * 0.18, 2)
        delivery_fee = float(order.delivery_fee or 0)
        gross_total = round(subtotal + gst + delivery_fee, 2)
        refund_amount = float(order.refund_amount or 0)
        is_cancelled = order.status == "cancelled"
        is_refunded = order.payment_status == "refunded" or order.refund_status == "processed"
        if is_cancelled:
            recorded_sales = 0.0
        else:
            recorded_sales = gross_total
        if is_refunded:
            refund_amount = refund_amount if refund_amount > 0 else recorded_sales
        net_total = 0.0 if is_cancelled else round(recorded_sales - refund_amount, 2)
        placed_at = order.placed_at.isoformat() if order.placed_at else None
        day = placed_at[:10] if placed_at else "Unknown"

        daily = daily_totals.setdefault(day, {
            "date": day,
            "order_count": 0,
            "gross_sales": 0.0,
            "net_sales": 0.0,
            "refunds": 0.0,
        })
        daily["order_count"] += 1
        daily["gross_sales"] += recorded_sales
        daily["net_sales"] += net_total
        if is_refunded:
            daily["refunds"] += refund_amount

        order_rows.append({
            "id": order.id,
            "placed_at": placed_at,
            "date": day,
            "customer_name": order.customer_name or "Guest",
            "customer_phone": order.customer_phone,
            "delivery_address": order.delivery_address,
            "status": order.status,
            "confirmation_status": order.confirmation_status,
            "payment_status": order.payment_status,
            "payment_provider": order.payment_provider,
            "payment_reference": order.payment_reference,
            "refund_status": order.refund_status,
            "refund_reason": order.refund_reason,
            "refund_requested_at": order.refund_requested_at.isoformat() if order.refund_requested_at else None,
            "refund_amount": round(refund_amount, 2),
            "cancellation_reason": order.cancellation_reason,
            "notes": order.notes,
            "items": item_rows,
            "subtotal": round(subtotal, 2),
            "gst": gst,
            "gst_rate_percent": 18,
            "delivery_fee": delivery_fee,
            "gross_total": gross_total,
            "net_total": round(net_total, 2),
        })

    daily_rows = sorted(daily_totals.values(), key=lambda row: row["date"], reverse=True)
    for row in daily_rows:
        row["gross_sales"] = round(row["gross_sales"], 2)
        row["net_sales"] = round(row["net_sales"], 2)
        row["refunds"] = round(row["refunds"], 2)

    gross_sales = sum(row["gross_sales"] for row in daily_rows)
    net_sales = sum(row["net_sales"] for row in daily_rows)
    refunds = sum(row["refunds"] for row in daily_rows)
    return {
        "orders": order_rows,
        "daily_totals": daily_rows,
        "summary": {
            "order_count": len(order_rows),
            "gross_sales": round(gross_sales, 2),
            "net_sales": round(net_sales, 2),
            "refunds": round(refunds, 2),
        },
    }


@router.post("/mine/{order_id}/cancel")
def cancel_my_order(
    order_id: int,
    payload: CancelRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == current_user.id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in {"placed", "confirmed"}:
        raise HTTPException(status_code=409, detail="This order can no longer be cancelled.")
    order.status = "cancelled"
    order.cancelled_at = datetime.now(timezone.utc)
    order.cancellation_reason = payload.reason
    order.confirmation_status = "cancelled"
    if order.payment_status == "paid":
        order.refund_status = "requested"
        order.refund_reason = payload.reason or "Customer cancelled a paid order"
        order.refund_requested_at = datetime.now(timezone.utc)
        order.refund_amount = float(sum(
            (float(item.unit_price or 0) * int(item.quantity) for item in order.items),
            0,
        ) + float(order.delivery_fee or 0))
    db.commit()
    return {
        "status": "cancelled",
        "order_id": order.id,
        "refund_status": order.refund_status,
        "message": "Order cancelled." + (" A refund request was submitted." if order.refund_status == "requested" else ""),
    }


@router.post("/mine/{order_id}/refund")
def request_my_refund(
    order_id: int,
    payload: CancelRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == current_user.id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in {"placed", "confirmed", "cancelled"}:
        raise HTTPException(status_code=409, detail="A refund cannot be requested for this order.")
    if order.payment_status != "paid":
        raise HTTPException(status_code=409, detail="A refund request is available only for paid orders.")
    if order.refund_status in {"approved", "processed"}:
        raise HTTPException(status_code=409, detail="A refund is already approved or processed.")

    subtotal = sum(
        (float(item.unit_price or 0) * int(item.quantity) for item in order.items),
        0,
    )
    gst = round(subtotal * 0.18, 2)
    order.refund_status = "requested"
    order.refund_reason = payload.reason or "Customer refund request"
    order.refund_requested_at = datetime.now(timezone.utc)
    order.refund_amount = round(subtotal + gst + float(order.delivery_fee or 0), 2)
    db.commit()
    return {"status": "requested", "order_id": order.id, "refund_status": order.refund_status}


@router.post("/{order_id}/confirm")
def confirm_order(
    order_id: int,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = "confirmed"
    order.confirmation_status = "confirmed"
    order.confirmed_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "confirmed", "order_id": order.id, "confirmed_at": order.confirmed_at.isoformat()}


@router.post("/{order_id}/payment")
def update_payment(
    order_id: int,
    payload: PaymentUpdateRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.payment_status = payload.payment_status
    order.payment_provider = payload.payment_provider
    order.payment_reference = payload.payment_reference or None
    db.commit()
    return {"status": "saved", "order_id": order.id, "payment_status": order.payment_status}


@router.post("/{order_id}/refund")
def update_refund(
    order_id: int,
    payload: RefundRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.refund_status = payload.refund_status
    order.refund_amount = payload.refund_amount
    if payload.refund_reason.strip():
        order.refund_reason = payload.refund_reason.strip()
    if payload.refund_status == "requested" and order.refund_requested_at is None:
        order.refund_requested_at = datetime.now(timezone.utc)
    if payload.refund_status == "processed":
        order.payment_status = "refunded"
    db.commit()
    return {"status": "saved", "order_id": order.id, "refund_status": order.refund_status}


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
