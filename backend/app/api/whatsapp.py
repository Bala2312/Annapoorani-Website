"""WhatsApp ordering bot endpoints (see app/services/whatsapp_service.py).

- GET  /api/whatsapp/webhook        Meta's one-time check when the webhook is saved
- POST /api/whatsapp/webhook        customer messages (signed by Meta)
- GET  /api/whatsapp/pay/{order_id} amount and UPI ID for the pay page (pay token)
- GET  /api/whatsapp/waitlist       admin: who asked to be told when we're live
- POST /api/whatsapp/waitlist/notify admin: tell them (free within 24 h, else paid template)
"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core import config as config_module
from app.core.security import require_permission
from app.db.session import get_db
from app.models.order import Order
from app.services import whatsapp_service
from app.services.order_service import OrderService
from app.services.payment_service import PaymentError, check_pay_token

logger = logging.getLogger("app.whatsapp")
router = APIRouter()


@router.get("/webhook")
def verify_webhook(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    expected = config_module.WHATSAPP_VERIFY_TOKEN
    if mode == "subscribe" and expected and token == expected:
        return PlainTextResponse(challenge[:200])
    raise HTTPException(status_code=403, detail="Verification failed.")


@router.post("/webhook")
async def receive_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    if not whatsapp_service.signature_ok(body, request.headers.get("X-Hub-Signature-256", "")):
        raise HTTPException(status_code=403, detail="Invalid signature.")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        return {"status": "ignored"}
    handled = 0
    for incoming in whatsapp_service.parse_webhook(payload if isinstance(payload, dict) else {}):
        try:
            replies = whatsapp_service.WhatsAppBot(db).handle(incoming)
            db.commit()
        except Exception as exc:  # one bad message must not block the rest
            db.rollback()
            logger.exception("WhatsApp message failed: %s", type(exc).__name__)
            replies = [whatsapp_service.text(incoming["wa_id"], "Sorry, something went wrong on our side. Please send *Hi* again.")]
        try:
            await whatsapp_service.send_messages(replies)
        except Exception as exc:
            logger.warning("WhatsApp reply not sent: %s", exc)
        handled += 1
    # Always 200 for a signed call, or Meta keeps re-sending the same message.
    return {"status": "ok", "handled": handled}


@router.get("/pay/{order_id}")
def pay_details(order_id: int, t: str = Query("", max_length=64), db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        check_pay_token(order, t)
    except PaymentError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    upi_id, payee = whatsapp_service.upi_details(whatsapp_service.operational_settings(db))
    totals = OrderService._order_totals(order)
    amount = totals.get("total_amount") or 0
    return {
        "order_id": order.id,
        "status": order.status,
        "payment_status": order.payment_status,
        "customer_name": order.customer_name,
        "items": [
            {"dish_name": item.dish.name, "quantity": item.quantity, "unit_price": float(item.unit_price or 0)}
            for item in order.items
        ],
        **totals,
        "upi_id": upi_id,
        "payee_name": payee,
        "upi_link": whatsapp_service.upi_link(upi_id, payee, float(amount), order.id),
    }


class NotifyRequest(BaseModel):
    include_paid: bool = False


@router.get("/waitlist")
def waitlist(db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    return whatsapp_service.waitlist_summary(db)


@router.post("/waitlist/notify")
async def notify(payload: NotifyRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("orders"))):
    if not config_module.whatsapp_configured():
        raise HTTPException(status_code=409, detail="WhatsApp is not connected yet.")
    result = await whatsapp_service.notify_waitlist(db, payload.include_paid)
    return {**result, **whatsapp_service.waitlist_summary(db)}
