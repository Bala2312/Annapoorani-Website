"""Razorpay checkout: unpaid orders stay hidden from the kitchen until paid."""
import hashlib
import hmac
import json

import pytest

from app.models.business_config import BusinessSetting
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.order import Order
from app.models.recipe import RecipeSOP

KEY_SECRET = "test_secret_abc123"
WEBHOOK_SECRET = "whsec_test_456"


@pytest.fixture()
def razorpay(monkeypatch):
    from app.core import config
    from app.services import payment_service

    monkeypatch.setattr(config, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(config, "RAZORPAY_KEY_SECRET", KEY_SECRET)
    monkeypatch.setattr(config, "RAZORPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    calls = []

    async def fake_post(url, payload):
        calls.append(payload)
        return {"id": f"order_RZP{len(calls)}", "amount": payload["amount"], "currency": "INR"}

    monkeypatch.setattr(payment_service, "_post_json", fake_post)
    return calls


def _setup(db, client, payment_mode="online"):
    db.add(BusinessSetting(key="operational", value=json.dumps({
        "public_ordering_enabled": True, "payment_mode": payment_mode,
        "order_confirmation_mode": "manual", "gst_rate": 5,
    })))
    rice = Ingredient(code="R_RICE", name="Rice", unit="kg", category="grain", current_stock=10, reorder_threshold=1)
    dish = Dish(code="R_DOSA", name="Dosa", description="t")
    db.add_all([rice, dish])
    db.flush()
    db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id, quantity_per_base_unit=0.1, base_unit_count=1, version_number=1))
    db.commit()
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    opened = client.post("/api/menu/open", headers=headers, json={"menu_items": [{"dish_id": dish.id, "unit_price": 60}]})
    assert opened.status_code == 200, opened.text
    client.cookies.clear()
    return headers, opened.json()["menu_id"], dish.id


def _place(client, menu_id, dish_id, method="online"):
    return client.post("/api/orders/public", json={
        "daily_menu_id": menu_id, "customer_name": "Pay Customer", "customer_phone": "+919876500000",
        "delivery_address": "5 Lake Road", "items": [{"dish_id": dish_id, "quantity": 2}], "policy_accepted": True,
        "payment_method": method,
    })


def test_online_payment_hides_order_until_verified(db, client, razorpay):
    headers, menu_id, dish_id = _setup(db, client)
    assert client.get("/api/settings/public").json()["online_payment"] is True

    placed = _place(client, menu_id, dish_id)
    assert placed.status_code == 200, placed.text
    body = placed.json()
    assert body["payment_required"] is True and body["status"] == "payment_pending"
    order_id, token = body["order_id"], body["pay_token"]
    assert client.get(f"/api/orders/service/{menu_id}", headers=headers).json()["orders"] == []

    assert client.post("/api/payments/razorpay/order", json={"order_id": order_id, "pay_token": "wrongtoken1"}).status_code == 403
    rzp = client.post("/api/payments/razorpay/order", json={"order_id": order_id, "pay_token": token})
    assert rzp.status_code == 200, rzp.text
    assert rzp.json()["amount"] == 12600  # (2 x 60) + 5% GST = 126.00
    assert rzp.json()["key_id"] == "rzp_test_key"
    again = client.post("/api/payments/razorpay/order", json={"order_id": order_id, "pay_token": token})
    assert again.json()["razorpay_order_id"] == rzp.json()["razorpay_order_id"] and len(razorpay) == 1

    rzp_order = rzp.json()["razorpay_order_id"]
    bad = client.post("/api/payments/razorpay/verify", json={
        "order_id": order_id, "pay_token": token, "razorpay_order_id": rzp_order,
        "razorpay_payment_id": "pay_ABC123", "razorpay_signature": "0" * 64,
    })
    assert bad.status_code == 409
    signature = hmac.new(KEY_SECRET.encode(), f"{rzp_order}|pay_ABC123".encode(), hashlib.sha256).hexdigest()
    ok = client.post("/api/payments/razorpay/verify", json={
        "order_id": order_id, "pay_token": token, "razorpay_order_id": rzp_order,
        "razorpay_payment_id": "pay_ABC123", "razorpay_signature": signature,
    })
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "placed" and ok.json()["payment_status"] == "paid"
    assert ok.json()["bill"]["total_amount"] == 126.0

    orders = client.get(f"/api/orders/service/{menu_id}", headers=headers).json()["orders"]
    assert [(o["id"], o["payment_status"], o["payment_provider"]) for o in orders] == [(order_id, "paid", "razorpay")]
    assert orders[0]["payment_reference"] == f"{rzp_order}|pay_ABC123"


def test_webhook_marks_paid_when_tab_was_closed(db, client, razorpay):
    headers, menu_id, dish_id = _setup(db, client)
    body = _place(client, menu_id, dish_id).json()
    rzp_order = client.post("/api/payments/razorpay/order", json={"order_id": body["order_id"], "pay_token": body["pay_token"]}).json()["razorpay_order_id"]
    event = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_WEB1", "order_id": rzp_order, "status": "captured", "notes": {"order_id": str(body["order_id"])},
    }}}}).encode()
    assert client.post("/api/payments/razorpay/webhook", content=event, headers={"X-Razorpay-Signature": "bad"}).status_code == 400
    signature = hmac.new(WEBHOOK_SECRET.encode(), event, hashlib.sha256).hexdigest()
    hook = client.post("/api/payments/razorpay/webhook", content=event, headers={"X-Razorpay-Signature": signature})
    assert hook.status_code == 200 and hook.json()["status"] == "ok"
    db.expire_all()
    order = db.query(Order).filter(Order.id == body["order_id"]).one()
    assert (order.status, order.payment_status) == ("placed", "paid")


def test_unpaid_orders_expire_and_manual_mode_unchanged(db, client, razorpay):
    from datetime import datetime, timedelta

    from app.services.payment_service import expire_unpaid_orders

    headers, menu_id, dish_id = _setup(db, client)
    body = _place(client, menu_id, dish_id).json()
    order = db.query(Order).filter(Order.id == body["order_id"]).one()
    order.placed_at = datetime.utcnow() - timedelta(hours=1)
    db.commit()
    assert expire_unpaid_orders(db) == 1
    db.refresh(order)
    assert order.status == "cancelled"


def test_manual_payment_mode_offers_cash_and_upi_only(db, client, razorpay):
    headers, menu_id, dish_id = _setup(db, client, payment_mode="manual")
    assert client.get("/api/settings/public").json()["online_payment"] is False
    assert _place(client, menu_id, dish_id, "online").status_code == 409
    body = _place(client, menu_id, dish_id, "upi").json()
    assert body["payment_required"] is False and body["status"] == "placed"
    assert body["bill"]["payment_provider"] == "upi"
    orders = client.get(f"/api/orders/service/{menu_id}", headers=headers).json()["orders"]
    assert [(o["payment_provider"], o["payment_status"]) for o in orders] == [("upi", "unpaid")]


def test_cash_still_allowed_when_online_is_on(db, client, razorpay):
    headers, menu_id, dish_id = _setup(db, client)
    body = _place(client, menu_id, dish_id, "cash").json()
    assert body["payment_required"] is False and body["status"] == "placed"
    assert body["bill"]["payment_provider"] == "cash"
