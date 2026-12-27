"""Razorpay checkout endpoints (see app/services/payment_service.py)."""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.order import Order
from app.services import payment_service
from app.services.payment_service import PaymentError

router = APIRouter()


class PayRequest(BaseModel):
    order_id: int = Field(gt=0)
    pay_token: str = Field(min_length=8, max_length=64)


class VerifyRequest(PayRequest):
    razorpay_order_id: str = Field(min_length=4, max_length=60)
    razorpay_payment_id: str = Field(min_length=4, max_length=60)
    razorpay_signature: str = Field(min_length=16, max_length=128)


def _order_for(db: Session, order_id: int, token: str, lock: bool = False) -> Order:
    query = db.query(Order).filter(Order.id == order_id)
    order = (query.with_for_update() if lock else query).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        payment_service.check_pay_token(order, token)
    except PaymentError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return order


@router.post("/razorpay/order")
async def create_razorpay_order(payload: PayRequest, db: Session = Depends(get_db)):
    order = _order_for(db, payload.order_id, payload.pay_token)
    try:
        return await payment_service.create_razorpay_order(db, order)
    except PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/razorpay/verify")
def verify_razorpay_payment(payload: VerifyRequest, db: Session = Depends(get_db)):
    from app.api.orders import _commit_order_event, _public_bill

    order = _order_for(db, payload.order_id, payload.pay_token, lock=True)
    try:
        notify = payment_service.verify_checkout_payment(
            db, order, payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature,
        )
    except PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if notify:
        _commit_order_event(db, order, "received; paid online" if order.status == "placed" else "cancelled; refund due")
    else:
        db.commit()
    db.refresh(order)
    return {"order_id": order.id, "status": order.status, "payment_status": order.payment_status, "bill": _public_bill(order)}


@router.post("/razorpay/webhook")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    """Razorpay calls this for payment.captured / order.paid (set it up in the dashboard)."""
    from app.api.orders import _commit_order_event

    body = await request.body()
    if not payment_service.webhook_signature_ok(body, request.headers.get("X-Razorpay-Signature", "")):
        raise HTTPException(status_code=400, detail="Invalid signature.")
    try:
        event = json.loads(body or b"{}")
        payment = event["payload"]["payment"]["entity"]
    except (ValueError, KeyError, TypeError):
        return {"status": "ignored"}
    if event.get("event") not in {"payment.captured", "order.paid"} or payment.get("status") != "captured":
        return {"status": "ignored"}
    rzp_order_id = str(payment.get("order_id") or "")
    notes = payment.get("notes") or {}
    order = None
    if isinstance(notes, dict) and str(notes.get("order_id", "")).isdigit():
        order = db.query(Order).filter(Order.id == int(notes["order_id"])).with_for_update().first()
    if order is None and rzp_order_id:
        order = db.query(Order).filter(Order.payment_reference.like(f"{rzp_order_id}%")).with_for_update().first()
    if order is None:
        return {"status": "unknown_order"}
    try:
        notify = payment_service.mark_paid(db, order, rzp_order_id, str(payment.get("id") or ""))
    except PaymentError:
        return {"status": "mismatch"}
    if notify:
        _commit_order_event(db, order, "received; paid online" if order.status == "placed" else "cancelled; refund due")
    return {"status": "ok"}
