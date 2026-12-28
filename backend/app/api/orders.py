from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, datetime, timezone

from app.core.security import get_current_user, get_optional_current_user, require_permission
from app.db.session import get_db
from app.api.auth import normalize_mobile_number
from app.core.business_time import business_day, iso_utc
from app.core.config import (
    BUSINESS_ADDRESS,
    BUSINESS_FSSAI,
    BUSINESS_PHONE,
    CLOUDFLARE_WORKERS,
    PAYMENT_MODE,
    PUBLIC_ORDER_RATE_LIMIT,
    PUBLIC_ORDER_RATE_WINDOW_SECONDS,
    public_ordering_is_enabled,
    razorpay_configured,
)
from app.core.rate_limit import RateLimitBackendUnavailable, RateLimiter, create_rate_limiter
from app.services import payment_service
from app.services.order_service import OrderService
from app.services.production_service import ProductionService
from app.models.order import Order
import json
import math
from decimal import Decimal

from app.core.pricing import round_rupees
from app.models.business_config import BusinessSetting
from app.models.user import User
from app.services.order_notification_service import (
    dispatch_order_notifications,
    enqueue_order_notifications,
)
from app.services.invoice_service import render_order_invoice

router = APIRouter()
public_order_limiter: RateLimiter = create_rate_limiter(
    PUBLIC_ORDER_RATE_LIMIT,
    PUBLIC_ORDER_RATE_WINDOW_SECONDS,
    "public-order",
)


def _order_gst_rate(order: Order) -> float:
    return float(order.gst_rate_percent if order.gst_rate_percent is not None else 18)


def _operational_settings(db: Session) -> dict:
    row = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
    try:
        saved = json.loads(row.value) if row else {}
    except json.JSONDecodeError:
        return {}
    return saved if isinstance(saved, dict) else {}


def _locked_order(db: Session, *conditions) -> Order | None:
    """Load an order for a change. The row lock makes a customer's cancel and the
    kitchen's accept wait for each other, so only one of them can win."""
    return db.query(Order).filter(*conditions).with_for_update().first()


def _refund_total(order: Order) -> float:
    return OrderService._order_totals(order)["total_amount"] or 0.0


def _customer_can_cancel(order: Order) -> bool:
    # After the lock the ingredients are allocated and the batch is being cooked.
    return (
        order.status in {"placed", "confirmed"}
        and order.payment_status != "refunded"
        and not (order.daily_menu and order.daily_menu.status == "locked")
    )


def _customer_can_request_refund(order: Order) -> bool:
    return (
        order.payment_status == "paid"
        and order.status in {"placed", "included_in_batch", "confirmed", "cancelled"}
        and (order.refund_status or "none") == "none"
    )


def _commit_order_event(db: Session, order: Order, event: str) -> dict[str, str]:
    outbox_ids, delivery = enqueue_order_notifications(db, order, event)
    db.commit()
    if outbox_ids and not CLOUDFLARE_WORKERS:
        delivery.update(dispatch_order_notifications(db, outbox_ids))
    return delivery


class OrderItemInput(BaseModel):
    dish_id: int = Field(..., gt=0)
    # Bounded so a single request cannot create absurd totals or overflow columns.
    quantity: int = Field(default=1, ge=1, le=500)
    notes: str = Field(default="", max_length=255)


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
    @field_validator("customer_name", "customer_phone", "notes", "delivery_address")
    @classmethod
    def _no_nul(cls, value: str) -> str:
        if "\x00" in value:  # PostgreSQL text cannot hold it
            raise ValueError("Text contains an unsupported character.")
        return value

    daily_menu_id: int
    customer_name: str = Field(..., min_length=2, max_length=150)
    customer_phone: str = Field(..., min_length=8, max_length=30)
    customer_email: EmailStr | None = None
    notes: str = Field(default="", max_length=255)
    website_url: str = Field(default="", max_length=255)
    items: List[OrderItemInput] = Field(min_length=1, max_length=50)
    delivery_address: str = Field(default="", max_length=1000)
    policy_accepted: bool = False
    # How the customer pays: cash or UPI to the delivery person, or online now (Razorpay).
    payment_method: str = Field(default="cash", pattern=r"^(cash|upi|online)$")


class OrderItemRequest(BaseModel):
    dish_id: int = Field(..., gt=0)
    # Bounded so a single request cannot create absurd totals or overflow columns.
    quantity: int = Field(default=1, ge=1, le=500)
    notes: str = Field(default="", max_length=255)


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


class OrderStatusUpdateRequest(BaseModel):
    status: str = Field(..., pattern=r"^(confirmed|preparing|ready|out_for_delivery|delivered|fulfilled|cancelled)$")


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
                items=[{"dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes} for item in payload.items],
                commit=False,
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
                commit=False,
            )
        # Counter orders pay today's GST from Settings, like website orders.
        gst_rate = float(_operational_settings(db).get("gst_rate", 18))
        order.gst_rate_percent = gst_rate if 0 <= gst_rate <= 100 else 18
        delivery = _commit_order_event(db, order, "received; payment pending")
        return {"message": "Order created", "order_id": order.id, "status": order.status, "notification_delivery": delivery}
    except ValueError as exc:
        db.rollback()  # release the menu row lock at once
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/public")
def create_public_order(
    payload: PublicOrderCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    setting_row = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
    try:
        saved = json.loads(setting_row.value) if setting_row else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="Ordering configuration is invalid.") from exc
    if not isinstance(saved, dict) or not public_ordering_is_enabled(saved):
        raise HTTPException(
            status_code=503,
            detail="Online ordering is switched off by the kitchen right now. Please try again a little later.",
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
    if not customer_phone or not 10 <= len(customer_phone.lstrip("+")) <= 13:
        raise HTTPException(status_code=422, detail="A valid mobile number is required.")
    delivery_address = payload.delivery_address.strip()
    if payload.delivery_address and len(delivery_address) < 5:
        raise HTTPException(status_code=422, detail="Enter the full delivery address.")
    per_dish: dict[int, int] = {}
    for item in payload.items:
        per_dish[item.dish_id] = per_dish.get(item.dish_id, 0) + item.quantity
    if max(per_dish.values()) > 500:
        raise HTTPException(status_code=422, detail="Too many of one dish. Please contact the kitchen for bulk orders.")
    try:
        if not isinstance(saved, dict):
            raise ValueError("Business fees and tax settings must be an object.")
        try:
            gst_rate = float(saved.get("gst_rate", 18))
            delivery_fee = float(saved.get("delivery_fee", 0))
            extra_fees = saved.get("extra_fees", {})
            if not isinstance(extra_fees, dict):
                raise ValueError
            extra_fee_values = [float(extra_fees.get(key, 0)) for key in ("packing_fee", "service_fee")]
            other_fees = sum(extra_fee_values)
        except (TypeError, ValueError) as exc:
            raise ValueError("Business fees and tax settings must contain valid numbers.") from exc
        if (
            not math.isfinite(gst_rate)
            or not math.isfinite(delivery_fee)
            or not all(math.isfinite(value) for value in extra_fee_values)
            or not 0 <= gst_rate <= 100
            or delivery_fee < 0
            or min(extra_fee_values, default=0) < 0
        ):
            raise ValueError("Business fees and tax settings must be non-negative and valid.")
        customer_id = (
            current_user.id
            if current_user and current_user.role and current_user.role.name == "customer"
            else None
        )
        pay_online = payload.payment_method == "online"
        order_items = [
            {"dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes}
            for item in payload.items
        ]
        existing = OrderService.find_recent_duplicate(
            db,
            daily_menu_id=payload.daily_menu_id,
            user_id=customer_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            delivery_address=delivery_address,
            notes=payload.notes.strip(),
            payment_provider=payment_service.PROVIDER if pay_online else payload.payment_method,
            items=order_items,
        )
        if existing is not None:
            reply = _public_order_reply(existing, saved, {}, duplicate=True)
            db.rollback()  # nothing changed; release the menu row lock
            return reply
        order = OrderService.create_order_with_items(
            db,
            daily_menu_id=payload.daily_menu_id,
            user_id=customer_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_email=payload.customer_email.lower() if payload.customer_email else (
                current_user.email if current_user and current_user.role and current_user.role.name == "customer" else None
            ),
            notes=payload.notes.strip(),
            items=order_items,
            require_price=True,
            commit=False,
        )
        order.delivery_address = delivery_address
        order.gst_rate_percent = gst_rate
        order.delivery_fee = delivery_fee
        order.other_fees = other_fees
        online_available = saved.get("payment_mode", PAYMENT_MODE) == "online" and razorpay_configured()
        if payload.payment_method == "online" and not online_available:
            raise ValueError("Online payment is not available right now. Please choose cash or UPI.")
        if not pay_online:
            order.payment_provider = payload.payment_method  # "cash" or "upi", collected on delivery
        if pay_online:
            # Not an order for the kitchen until Razorpay confirms the payment.
            order.status = payment_service.PENDING_STATUS
            order.payment_provider = payment_service.PROVIDER
            db.commit()
            delivery = {}
        else:
            delivery = _commit_order_event(db, order, "received; payment pending")
        db.refresh(order)
        return _public_order_reply(order, saved, delivery)
    except ValueError as exc:
        db.rollback()  # release the menu row lock at once
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _public_order_reply(order: Order, saved: dict, delivery: dict, duplicate: bool = False) -> dict:
    pay_online = order.status == payment_service.PENDING_STATUS
    return {
        "message": "This order was already placed." if duplicate else "Order created",
        "duplicate": duplicate,
        "order_id": order.id,
        "status": order.status,
        "payment_required": pay_online,
        "pay_token": payment_service.pay_token(order.id) if pay_online else None,
        "notification_delivery": delivery,
        "bill": {
            **_public_bill(order),
            "status": order.status,
            "kitchen_address": saved.get("kitchen_address") or BUSINESS_ADDRESS,
            "kitchen_phone": saved.get("business_phone") or BUSINESS_PHONE,
            "fssai_number": BUSINESS_FSSAI,
        },
    }


def _public_bill(order: Order) -> dict:
    """Itemised bill shown to the customer right after ordering (server prices only)."""
    return {
        "order_id": order.id,
        "placed_at": iso_utc(order.placed_at),
        "payment_status": order.payment_status,
        "payment_provider": order.payment_provider,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "customer_email": order.customer_email,
        "delivery_address": order.delivery_address,
        "items": [
            {
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                "line_total": round(float(item.unit_price) * item.quantity, 2) if item.unit_price is not None else None,
            }
            for item in order.items
        ],
        **OrderService._order_totals(order),
    }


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
                "customer_email": order.customer_email or (order.user.email if order.user else None),
                "delivery_address": order.delivery_address,
                "refund_status": order.refund_status,
                "delivery_fee": float(order.delivery_fee or 0),
                "refund_reason": order.refund_reason,
                "refund_amount": float(order.refund_amount or 0),
                "can_cancel": _customer_can_cancel(order),
                "can_refund": _customer_can_request_refund(order),
                "refund_requested_at": iso_utc(order.refund_requested_at),
                "placed_at": iso_utc(order.placed_at),
                "confirmed_at": iso_utc(order.confirmed_at),
                "status_updated_at": iso_utc(order.status_updated_at),
                "customer_name": order.customer_name,
                "items": [
                    {
                        "dish_id": item.dish_id,
                        "dish_name": item.dish.name,
                        "quantity": item.quantity,
                        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                    }
                    for item in order.items
                ],
                **OrderService._order_totals(order),
            }
            for order in orders
        ]
    }


@router.get("/mine/{order_id}/invoice", response_class=HTMLResponse)
def my_order_invoice(
    order_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == current_user.id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if any(item.unit_price is None for item in order.items):
        raise HTTPException(status_code=409, detail="A receipt is not available until all order items have configured prices.")
    return HTMLResponse(
        render_order_invoice(order, current_user.full_name),
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/sales/ledger")
def sales_ledger(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    # Unpaid online checkouts are not sales (they expire after 30 minutes).
    orders = db.query(Order).filter(Order.status != "payment_pending").order_by(Order.placed_at.desc()).all()
    order_rows = []
    daily_totals = {}

    for order in orders:
        item_rows = []
        for item in order.items:
            unit_price = float(item.unit_price or 0)
            line_total = unit_price * int(item.quantity)
            item_rows.append({
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price": unit_price,
                "line_total": round(line_total, 2),
                "notes": item.notes,
            })

        gst_rate = _order_gst_rate(order)
        subtotal = float(round_rupees(sum(
            (Decimal(str(item.unit_price or 0)) * int(item.quantity) for item in order.items), Decimal("0")
        )))
        gst = float(round_rupees(Decimal(str(subtotal)) * Decimal(str(gst_rate)) / 100))
        delivery_fee = float(order.delivery_fee or 0)
        other_fees = float(order.other_fees or 0)
        gross_total = round(subtotal + gst + delivery_fee + other_fees, 2)
        refund_amount = float(order.refund_amount or 0)
        is_cancelled = order.status == "cancelled"
        is_refunded = order.payment_status == "refunded" or order.refund_status == "processed"
        if is_cancelled:
            recorded_sales = 0.0
        else:
            recorded_sales = gross_total
        if is_refunded:
            refund_amount = refund_amount if refund_amount > 0 else recorded_sales
        net_total = 0.0 if is_cancelled else round(recorded_sales - (refund_amount if is_refunded else 0.0), 2)
        placed_at = iso_utc(order.placed_at)
        day = business_day(order.placed_at) if order.placed_at else "Unknown"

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
        if is_refunded and not is_cancelled:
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
            "refund_requested_at": iso_utc(order.refund_requested_at),
            "refund_amount": round(refund_amount, 2),
            "cancellation_reason": order.cancellation_reason,
            "notes": order.notes,
            "items": item_rows,
            "subtotal": round(subtotal, 2),
            "gst": gst,
            "gst_rate_percent": gst_rate,
            "delivery_fee": delivery_fee,
            "other_fees": other_fees,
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
    order = _locked_order(db, Order.id == order_id, Order.user_id == current_user.id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if not _customer_can_cancel(order):
        db.rollback()
        raise HTTPException(status_code=409, detail="This order can no longer be cancelled.")
    order.status = "cancelled"
    order.cancelled_at = datetime.now(timezone.utc)
    order.status_updated_at = order.cancelled_at
    order.cancellation_reason = payload.reason
    order.confirmation_status = "cancelled"
    if order.payment_status == "paid":
        order.refund_status = "requested"
        order.refund_reason = payload.reason or "Customer cancelled a paid order"
        order.refund_requested_at = datetime.now(timezone.utc)
        order.refund_amount = _refund_total(order)
    delivery = _commit_order_event(db, order, "cancelled")
    return {
        "status": "cancelled",
        "order_id": order.id,
        "refund_status": order.refund_status,
        "message": "Order cancelled." + (" A refund request was submitted." if order.refund_status == "requested" else ""),
        "notification_delivery": delivery,
    }


@router.post("/mine/{order_id}/refund")
def request_my_refund(
    order_id: int,
    payload: CancelRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    order = _locked_order(db, Order.id == order_id, Order.user_id == current_user.id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in {"placed", "included_in_batch", "confirmed", "cancelled"}:
        raise HTTPException(status_code=409, detail="A refund cannot be requested for this order.")
    if order.payment_status != "paid":
        raise HTTPException(status_code=409, detail="A refund request is available only for paid orders.")
    if order.refund_status == "requested":
        raise HTTPException(status_code=409, detail="Your refund request is already with the kitchen.")
    if order.refund_status in {"approved", "processed", "rejected"}:
        raise HTTPException(status_code=409, detail="The kitchen has already decided on this refund.")

    order.refund_status = "requested"
    order.refund_reason = payload.reason or "Customer refund request"
    order.refund_requested_at = datetime.now(timezone.utc)
    order.refund_amount = _refund_total(order)
    delivery = _commit_order_event(db, order, "refund requested")
    return {"status": "requested", "order_id": order.id, "refund_status": order.refund_status, "notification_delivery": delivery}


@router.post("/{order_id}/confirm")
def confirm_order(
    order_id: int,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = _locked_order(db, Order.id == order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == "confirmed":
        return {
            "status": "confirmed",
            "order_id": order.id,
            "confirmed_at": iso_utc(order.confirmed_at),
            "notification_delivery": {},
        }
    if order.status not in {"placed", "included_in_batch"}:
        raise HTTPException(status_code=409, detail="This order can no longer be confirmed.")
    order.status = "confirmed"
    order.confirmation_status = "confirmed"
    order.confirmed_at = datetime.now(timezone.utc)
    order.status_updated_at = order.confirmed_at
    delivery = _commit_order_event(db, order, "confirmed")
    return {"status": "confirmed", "order_id": order.id, "confirmed_at": iso_utc(order.confirmed_at), "notification_delivery": delivery}


@router.post("/{order_id}/status")
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdateRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = _locked_order(db, Order.id == order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    allowed_next = {
        "placed": {"confirmed", "preparing", "cancelled"},
        "included_in_batch": {"preparing", "cancelled"},
        # "Packed" on the kitchen order card sends the order straight out for delivery.
        "confirmed": {"preparing", "out_for_delivery", "cancelled"},
        "preparing": {"ready", "out_for_delivery", "cancelled"},
        "ready": {"out_for_delivery", "delivered", "fulfilled"},
        "out_for_delivery": {"delivered"},
    }
    if payload.status == order.status:
        return {"status": order.status, "order_id": order.id, "notification_delivery": {}}
    if payload.status not in allowed_next.get(order.status, set()):
        raise HTTPException(status_code=409, detail=f"Order cannot move from {order.status} to {payload.status}.")
    order.status = payload.status
    order.status_updated_at = datetime.now(timezone.utc)
    if payload.status == "confirmed":
        order.confirmation_status = "confirmed"
        order.confirmed_at = order.status_updated_at
    if payload.status == "cancelled":
        order.confirmation_status = "cancelled"
        order.cancelled_at = order.status_updated_at
        if order.payment_status == "paid":
            order.refund_status = "requested"
            order.refund_reason = "Order cancelled by the kitchen"
            order.refund_requested_at = order.status_updated_at
            order.refund_amount = _refund_total(order)
    event = payload.status.replace("_", " ")
    if order.payment_status != "paid":
        event = f"{event}; payment pending"
    delivery = _commit_order_event(db, order, event)
    return {"status": order.status, "order_id": order.id, "notification_delivery": delivery}


@router.post("/{order_id}/payment")
def update_payment(
    order_id: int,
    payload: PaymentUpdateRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = _locked_order(db, Order.id == order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    previous_payment_status = order.payment_status
    order.payment_status = payload.payment_status
    order.payment_provider = payload.payment_provider
    order.payment_reference = payload.payment_reference or None
    delivery = {}
    if previous_payment_status != order.payment_status:
        delivery = _commit_order_event(db, order, f"payment {order.payment_status}")
    else:
        db.commit()
    return {"status": "saved", "order_id": order.id, "payment_status": order.payment_status, "notification_delivery": delivery}


class PaymentReceivedRequest(BaseModel):
    payment_reference: str = Field(default="", max_length=150)


@router.post("/{order_id}/payment-received")
def payment_received(
    order_id: int,
    payload: PaymentReceivedRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    """The kitchen saw the UPI payment: mark it paid and confirm the order in one tap."""
    order = _locked_order(db, Order.id == order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.payment_status == "paid":
        db.rollback()
        return {"status": order.status, "order_id": order.id, "payment_status": "paid", "notification_delivery": {}}
    if order.status in {"cancelled", payment_service.PENDING_STATUS}:
        raise HTTPException(status_code=409, detail="This order is not waiting for a payment.")
    order.payment_status = "paid"
    if payload.payment_reference.strip():
        order.payment_reference = payload.payment_reference.strip()
    event = "payment paid"
    if order.status in {"placed", "included_in_batch"}:
        order.status = "confirmed"
        order.confirmation_status = "confirmed"
        order.confirmed_at = datetime.now(timezone.utc)
        order.status_updated_at = order.confirmed_at
        event = "payment received; order confirmed"
    delivery = _commit_order_event(db, order, event)
    return {"status": order.status, "order_id": order.id, "payment_status": order.payment_status, "notification_delivery": delivery}


@router.post("/{order_id}/refund")
def update_refund(
    order_id: int,
    payload: RefundRequest,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = _locked_order(db, Order.id == order_id)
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
    delivery = _commit_order_event(db, order, f"refund {order.refund_status}")
    return {"status": "saved", "order_id": order.id, "refund_status": order.refund_status, "notification_delivery": delivery}


@router.get("/{order_id}/invoice", response_class=HTMLResponse)
def order_invoice(
    order_id: int,
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("orders")),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if any(item.unit_price is None for item in order.items):
        raise HTTPException(status_code=409, detail="A receipt is not available until all order items have configured prices.")
    return HTMLResponse(render_order_invoice(order), headers={"Cache-Control": "private, no-store"})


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
    ], **OrderService._order_totals(order)}
