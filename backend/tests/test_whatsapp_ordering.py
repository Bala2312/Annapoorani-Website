"""WhatsApp ordering bot: Hi -> menu -> cart -> address -> confirm -> UPI link -> kitchen."""
import hashlib
import hmac
import json

import pytest

from app.models.business_config import BusinessSetting
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.order import Order
from app.models.recipe import RecipeSOP
from app.models.whatsapp import WhatsAppSession

APP_SECRET = "wa_app_secret_test"
CUSTOMER = "919876543210"


@pytest.fixture()
def wa(monkeypatch):
    from app.core import config
    from app.services import whatsapp_service

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "123")
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(config, "WHATSAPP_VERIFY_TOKEN", "verify-me")
    sent = []

    async def fake_post(payload):
        sent.append(payload)
        return {"messages": [{"id": "wamid.out"}]}

    monkeypatch.setattr(whatsapp_service, "_post", fake_post)
    return sent


def _setup(db, client, open_service=True):
    db.add(BusinessSetting(key="operational", value=json.dumps({
        "public_ordering_enabled": True, "payment_mode": "manual",
        "order_confirmation_mode": "manual", "gst_rate": 5, "delivery_fee": 20,
    })))
    rice = Ingredient(code="W_RICE", name="Rice", unit="kg", category="grain", current_stock=10, reorder_threshold=1)
    dosa = Dish(code="W_DOSA", name="Masala Dosa", description="crispy")
    idli = Dish(code="W_IDLI", name="Idli", description="soft")
    db.add_all([rice, dosa, idli])
    db.flush()
    for dish in (dosa, idli):
        db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id, quantity_per_base_unit=0.1, base_unit_count=1, version_number=1))
    db.commit()
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    if open_service:
        opened = client.post("/api/menu/open", headers=headers, json={"menu_items": [
            {"dish_id": dosa.id, "unit_price": 60}, {"dish_id": idli.id, "unit_price": 40},
        ]})
        assert opened.status_code == 200, opened.text
    client.cookies.clear()
    return headers, dosa.id, idli.id


_counter = {"n": 0}


def _send(client, kind, value):
    _counter["n"] += 1
    if kind == "text":
        message = {"from": CUSTOMER, "id": f"wamid.{_counter['n']}", "type": "text", "text": {"body": value}}
    else:
        key = "list_reply" if value.startswith(("dish:", "page:")) else "button_reply"
        message = {"from": CUSTOMER, "id": f"wamid.{_counter['n']}", "type": "interactive",
                   "interactive": {"type": key, key: {"id": value, "title": value}}}
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": CUSTOMER, "profile": {"name": "Priya Raman"}}],
        "messages": [message],
    }}]}]}
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    response = client.post("/api/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"})
    assert response.status_code == 200, response.text
    return body, signature


def test_webhook_verification_and_signature(client, db, wa):
    ok = client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"})
    assert bad.status_code == 403
    forged = client.post("/api/whatsapp/webhook", content=b"{}", headers={"X-Hub-Signature-256": "sha256=00"})
    assert forged.status_code == 403


def test_closed_kitchen_puts_customer_on_waitlist(client, db, wa):
    headers, _, _ = _setup(db, client, open_service=False)
    _send(client, "text", "Hi")
    assert "Hold on" in wa[-1]["text"]["body"]
    summary = client.get("/api/whatsapp/waitlist", headers=headers).json()
    assert summary["waiting"] == 1 and summary["free_now"] == 1
    sent = client.post("/api/whatsapp/waitlist/notify", headers=headers, json={}).json()
    assert sent["sent_free"] == 1 and sent["waiting"] == 0
    assert "We're live" in wa[-1]["text"]["body"]


def test_full_whatsapp_order_reaches_kitchen_and_payment_confirms(client, db, wa):
    headers, dosa_id, idli_id = _setup(db, client)
    _send(client, "text", "Hi")
    menu = wa[-1]["interactive"]
    assert menu["type"] == "list"
    rows = menu["action"]["sections"][0]["rows"]
    assert {r["id"] for r in rows} == {f"dish:{dosa_id}", f"dish:{idli_id}"}

    _send(client, "choice", f"dish:{dosa_id}")
    assert wa[-1]["interactive"]["action"]["buttons"][1]["reply"]["id"] == "qty:2"
    _send(client, "choice", "qty:2")
    assert "Masala Dosa × 2" in wa[-1]["interactive"]["body"]["text"]
    _send(client, "choice", "add_more")
    _send(client, "choice", f"dish:{idli_id}")
    _send(client, "text", "3")
    cart = wa[-1]["interactive"]["body"]["text"]
    assert "Idli × 3" in cart and "₹240" in cart

    _send(client, "choice", "place_order")
    assert "delivery address" in wa[-1]["text"]["body"]
    _send(client, "text", "12 Lake View Road, Anna Nagar")
    assert "door" in wa[-1]["text"]["body"]
    _send(client, "text", "Flat 4B")
    preview = wa[-1]["interactive"]["body"]["text"]
    # 240 + 5% GST (12) + delivery 20 = 272
    assert "Total: ₹272" in preview and "Flat 4B, 12 Lake View Road" in preview
    _send(client, "choice", "add_note")
    _send(client, "text", "less spicy")
    assert "less spicy" in wa[-1]["interactive"]["body"]["text"]
    _send(client, "choice", "confirm_order")
    placed = wa[-1]["text"]["body"]
    assert "Order #" in placed and "₹272" in placed and "/pay.html?o=" in placed and "anulavanya2026@oksbi" in placed

    order = db.query(Order).order_by(Order.id.desc()).first()
    db.refresh(order)
    assert order.source == "whatsapp" and order.payment_provider == "upi_link" and order.payment_status == "unpaid"
    assert order.customer_phone == "+919876543210" and order.customer_name == "Priya Raman"
    assert order.notes == "less spicy" and order.delivery_address.startswith("Flat 4B")

    # Customer pastes the UTR; the kitchen sees it on the card.
    _send(client, "text", "UTR 412345678901")
    db.refresh(order)
    assert order.payment_reference == "UTR 412345678901"

    # Pay page gets the UPI deep link (needs the token from the link).
    from app.services.payment_service import pay_token
    pay = client.get(f"/api/whatsapp/pay/{order.id}", params={"t": pay_token(order.id)}).json()
    assert pay["total_amount"] == 272 and pay["upi_link"].startswith("upi://pay?pa=anulavanya2026@oksbi")
    assert "am=272.00" in pay["upi_link"]
    assert client.get(f"/api/whatsapp/pay/{order.id}", params={"t": "wrongtoken"}).status_code == 403

    listed = client.get(f"/api/orders/service/{order.daily_menu_id}", headers=headers).json()["orders"]
    card = next(o for o in listed if o["id"] == order.id)
    assert card["source"] == "whatsapp" and card["customer_phone"] == "+919876543210"
    assert card["delivery_address"].startswith("Flat 4B") and len(card["items"]) == 2

    done = client.post(f"/api/orders/{order.id}/payment-received", headers=headers, json={})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "confirmed" and done.json()["payment_status"] == "paid"
    again = client.post(f"/api/orders/{order.id}/payment-received", headers=headers, json={})
    assert again.json()["payment_status"] == "paid"


def test_repeated_webhook_is_ignored_and_hi_resumes_cart(client, db, wa):
    _, dosa_id, _ = _setup(db, client)
    _send(client, "text", "Hi")
    _send(client, "choice", f"dish:{dosa_id}")
    body, signature = _send(client, "choice", "qty:1")
    count = len(wa)
    client.post("/api/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": signature})
    assert len(wa) == count  # Meta re-sent the same message: no second reply
    _send(client, "text", "hi")
    resumed = wa[-1]["interactive"]["body"]["text"]
    assert "Welcome back" in resumed and "Masala Dosa × 1" in resumed
    session = db.query(WhatsAppSession).filter_by(wa_id=CUSTOMER).one()
    assert json.loads(session.cart)["items"] == {str(dosa_id): 1}


def test_whatsapp_updates_queue_for_whatsapp_orders(db, monkeypatch):
    from app.core import config
    from app.services.order_notification_service import enqueue_order_notifications

    from app.services import order_notification_service

    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(order_notification_service, "render_order_email", lambda order, event: ("t", "<p>t</p>"))
    order = Order(id=999001, daily_menu_id=1, customer_name="P", customer_phone="+919876543210", source="whatsapp",
                  status="confirmed", payment_status="unpaid")
    ids, delivery = enqueue_order_notifications(db, order, "out for delivery")
    assert delivery.get("whatsapp") == "queued" and "sms" not in delivery
    ids, delivery = enqueue_order_notifications(db, order, "received; payment pending")
    assert "whatsapp" not in delivery
    db.rollback()
