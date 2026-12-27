"""Razorpay online payment for website orders.

Flow (Razorpay Standard Checkout):
1. POST /api/orders/public saves the order as "payment_pending" (the kitchen
   does not see it yet) and returns a pay token.
2. POST /api/payments/razorpay/order creates a Razorpay order for the bill total.
3. The customer pays in Razorpay's popup (UPI, cards, netbanking, wallets).
4. POST /api/payments/razorpay/verify checks Razorpay's signature, marks the
   order paid and "placed", and the kitchen gets it like any other order.
   The /webhook endpoint does the same if the customer closes the tab early.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core import config as config_module
from app.models.order import Order

PROVIDER = "razorpay"
PENDING_STATUS = "payment_pending"
RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"
# Unpaid website orders are dropped after this long (the hourly cron does it).
PAYMENT_WINDOW = timedelta(minutes=30)


class PaymentError(ValueError):
    pass


def pay_token(order_id: int) -> str:
    """Proof that the caller placed this order (guest checkout has no login)."""
    secret = (config_module.SECRET_KEY or "dev-secret").encode()
    return hmac.new(secret, f"pay:{order_id}".encode(), hashlib.sha256).hexdigest()[:32]


def check_pay_token(order: Order, token: str) -> None:
    if not token or not hmac.compare_digest(pay_token(order.id), str(token)):
        raise PaymentError("This payment link is not valid for the order.")


def amount_paise(order: Order) -> int:
    from app.services.order_service import OrderService

    total = OrderService._order_totals(order).get("total_amount")
    if total is None or total <= 0:
        raise PaymentError("This order has no payable total.")
    return int((Decimal(str(total)) * 100).quantize(Decimal("1")))


def split_reference(order: Order) -> tuple[str, str]:
    """payment_reference holds "<razorpay order id>|<razorpay payment id>"."""
    if order.payment_provider != PROVIDER or not order.payment_reference:
        return "", ""
    rzp_order, _, rzp_payment = order.payment_reference.partition("|")
    return rzp_order, rzp_payment


def _basic_auth() -> str:
    raw = f"{config_module.RAZORPAY_KEY_ID}:{config_module.RAZORPAY_KEY_SECRET}".encode()
    return "Basic " + base64.b64encode(raw).decode()


async def _post_json(url: str, payload: dict) -> dict:
    body = json.dumps(payload)
    headers = {"Authorization": _basic_auth(), "Content-Type": "application/json"}
    if config_module.CLOUDFLARE_WORKERS:
        from js import Object, fetch
        from pyodide.ffi import to_js

        response = await fetch(url, to_js({"method": "POST", "headers": headers, "body": body}, dict_converter=Object.fromEntries))
        text = await response.text()
        status = int(response.status)
    else:
        import asyncio
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        def call():
            request = Request(url, data=body.encode(), method="POST", headers=headers)
            try:
                with urlopen(request, timeout=15) as reply:
                    return reply.status, reply.read().decode()
            except HTTPError as exc:
                return exc.code, exc.read().decode(errors="replace")

        status, text = await asyncio.to_thread(call)
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        data = {}
    if status >= 300:
        description = (data.get("error") or {}).get("description") if isinstance(data, dict) else None
        raise PaymentError(f"Razorpay refused the payment request{': ' + description if description else ''}.")
    return data


async def create_razorpay_order(db: Session, order: Order) -> dict:
    if not config_module.razorpay_configured():
        raise PaymentError("Online payment is not set up yet.")
    if order.status != PENDING_STATUS:
        raise PaymentError("This order does not need payment.")
    amount = amount_paise(order)
    rzp_order_id, _ = split_reference(order)
    if not rzp_order_id:
        created = await _post_json(RAZORPAY_ORDERS_URL, {
            "amount": amount,
            "currency": "INR",
            "receipt": f"annapoorani-{order.id}",
            "notes": {"order_id": str(order.id)},
        })
        rzp_order_id = str(created.get("id") or "")
        if not rzp_order_id:
            raise PaymentError("Razorpay did not return an order.")
        order.payment_provider = PROVIDER
        order.payment_reference = rzp_order_id
        db.commit()
    return {
        "key_id": config_module.RAZORPAY_KEY_ID,
        "razorpay_order_id": rzp_order_id,
        "amount": amount,
        "currency": "INR",
        "order_id": order.id,
        "name": order.customer_name,
        "email": order.customer_email or "",
        "contact": order.customer_phone or "",
    }


def _checkout_signature_ok(rzp_order_id: str, rzp_payment_id: str, signature: str) -> bool:
    expected = hmac.new(
        config_module.RAZORPAY_KEY_SECRET.encode(),
        f"{rzp_order_id}|{rzp_payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, str(signature))


def webhook_signature_ok(body: bytes, signature: str) -> bool:
    secret = config_module.RAZORPAY_WEBHOOK_SECRET
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature))


def mark_paid(db: Session, order: Order, rzp_order_id: str, rzp_payment_id: str) -> bool:
    """Record a captured payment. Returns True when the kitchen should be notified."""
    stored_order_id, stored_payment_id = split_reference(order)
    if stored_order_id and stored_order_id != rzp_order_id:
        raise PaymentError("The payment does not belong to this order.")
    if order.payment_status == "paid":
        return False
    now = datetime.now(timezone.utc)
    naive_now = now.replace(tzinfo=None)  # placed_at/cancelled_at/refund_* are naive UTC columns
    order.payment_status = "paid"
    order.payment_provider = PROVIDER
    order.payment_reference = f"{rzp_order_id}|{rzp_payment_id}"[:150]
    if order.status == PENDING_STATUS:
        menu = order.daily_menu
        if menu is not None and menu.status != "published":
            # Paid after the kitchen locked the service: keep the money traceable
            # and flag a refund instead of slipping it into a locked batch.
            order.status = "cancelled"
            order.confirmation_status = "cancelled"
            order.cancelled_at = naive_now
            order.refund_status = "requested"
            order.refund_reason = "Paid after the kitchen closed the service"
            order.refund_requested_at = naive_now
            order.refund_amount = round(amount_paise(order) / 100, 2)
        else:
            order.status = "placed"
            order.placed_at = naive_now
    order.status_updated_at = now
    return True


def verify_checkout_payment(db: Session, order: Order, rzp_order_id: str, rzp_payment_id: str, signature: str) -> bool:
    if not config_module.razorpay_configured():
        raise PaymentError("Online payment is not set up yet.")
    if not _checkout_signature_ok(rzp_order_id, rzp_payment_id, signature):
        raise PaymentError("The payment could not be verified. If money was taken, it will be matched automatically.")
    return mark_paid(db, order, rzp_order_id, rzp_payment_id)


def expire_unpaid_orders(db: Session) -> int:
    now = datetime.now(timezone.utc)
    cutoff = (now - PAYMENT_WINDOW).replace(tzinfo=None)
    stale = db.query(Order).filter(Order.status == PENDING_STATUS, Order.placed_at < cutoff).with_for_update(skip_locked=True).all()
    count = 0
    for order in stale:
        order.status = "cancelled"
        order.confirmation_status = "payment_timeout"
        order.cancellation_reason = "Online payment was not completed in time."
        order.cancelled_at = now.replace(tzinfo=None)
        order.status_updated_at = now
        count += 1
    if count:
        db.commit()
    return count
