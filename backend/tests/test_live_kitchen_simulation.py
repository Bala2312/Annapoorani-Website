"""Regressions found by the 1-admin + 6-customer simulation (27 Dec 2026)."""
import inspect
import json

import pytest

from app.models.business_config import BusinessSetting
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.order import Order
from app.models.recipe import RecipeSOP
from app.models.role import Role
from app.models.user import User
from app.core.security import create_access_token, hash_password


def _customer(db, name):
    role = db.query(Role).filter(Role.name == "customer").first()
    if role is None:
        role = Role(name="customer", description="customer")
        db.add(role)
        db.flush()
    user = User(username=name, email=f"{name}@example.com", mobile_number=None, password_hash=hash_password("Food@1234", db),
                full_name=name, role_id=role.id, is_active=True, otp_verified=True)
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.username)}"}


@pytest.fixture
def kitchen(db, client):
    db.add(BusinessSetting(key="operational", value=json.dumps({
        "gst_rate": 5, "delivery_fee": 20, "extra_fees": {"packing_fee": 5.5}, "kitchen_address": "7 Temple Road, Chennai",
    })))
    rice = Ingredient(code="SIM_RICE", name="Rice", unit="kg", category="grain", current_stock=0.1)
    peanut = Ingredient(code="SIM_NUT", name="Peanut", unit="kg", category="nuts", current_stock=5)
    db.add_all([rice, peanut])
    db.flush()
    ids = []
    for name, price in (("Sim Dosa", 60.55), ("Sim Lemon Rice", 70.35), ("Sim Vada", 20), ("Sim Coffee", 25)):
        dish = Dish(code=name, name=name, description="", is_active=True)
        db.add(dish)
        db.flush()
        db.add(RecipeSOP(dish_id=dish.id, ingredient_id=(peanut if "Lemon" in name else rice).id, quantity_per_base_unit=0.1, base_unit_count=1))
        ids.append((dish.id, price))
    db.commit()
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    admin = {"Authorization": f"Bearer {login.json()['access_token']}"}
    opened = client.post("/api/menu/open", headers=admin, json={"menu_items": [{"dish_id": i, "unit_price": p} for i, p in ids]})
    assert opened.status_code == 200, opened.text
    client.cookies.clear()
    return {"admin": admin, "menu_id": opened.json()["menu_id"], "dishes": [i for i, _ in ids]}


def _order(client, kitchen, headers, quantities=(1, 0, 0, 0), **extra):
    return client.post("/api/orders/public", headers=headers, json={
        "daily_menu_id": kitchen["menu_id"], "customer_name": "Sim Customer", "customer_phone": "9000000001",
        "delivery_address": "1 Gandhi Street, Chennai", "policy_accepted": True,
        "items": [{"dish_id": d, "quantity": q} for d, q in zip(kitchen["dishes"], quantities) if q], **extra,
    })


def test_auth_dependencies_do_not_block_the_event_loop():
    from app.core import security

    assert not inspect.iscoroutinefunction(security.get_current_user)
    assert not inspect.iscoroutinefunction(security.get_optional_current_user)
    assert not inspect.iscoroutinefunction(security.require_permission("orders"))


def test_resent_order_is_not_placed_twice(db, client, kitchen):
    _, headers = _customer(db, "simrepeat")
    first, again = _order(client, kitchen, headers), _order(client, kitchen, headers)
    assert again.status_code == 200
    assert again.json()["order_id"] == first.json()["order_id"]
    assert again.json()["duplicate"] is True and first.json()["duplicate"] is False
    # A different basket, or the same one after cancelling, is a real new order.
    assert _order(client, kitchen, headers, (2, 0, 0, 0)).json()["order_id"] != first.json()["order_id"]
    client.post(f"/api/orders/mine/{first.json()['order_id']}/cancel", headers=headers, json={})
    assert _order(client, kitchen, headers).json()["duplicate"] is False
    # Another customer's identical basket is theirs.
    _, other = _customer(db, "simother")
    assert _order(client, kitchen, other).json()["duplicate"] is False


def test_receipt_api_and_ledger_agree_to_the_paisa(db, client, kitchen):
    _, headers = _customer(db, "simmoney")
    placed = _order(client, kitchen, headers, (1, 1, 2, 6)).json()
    assert placed["bill"]["gst"] == 16.05  # 320.90 x 5% = 16.045, half a paisa rounds up
    assert placed["bill"]["total_amount"] == 362.45
    receipt = client.get(f"/api/orders/mine/{placed['order_id']}/invoice", headers=headers).text
    assert "INR 362.45" in receipt and "INR 16.05" in receipt
    assert "7 Temple Road, Chennai" in receipt and "Sri Annapoorani Veg Delight" in receipt
    assert "Cloud Kitchen" not in receipt and "not configured" not in receipt
    ledger = client.get("/api/orders/sales/ledger", headers=kitchen["admin"]).json()
    assert next(o for o in ledger["orders"] if o["id"] == placed["order_id"])["gross_total"] == 362.45


def test_order_times_carry_an_offset(db, client, kitchen):
    _, headers = _customer(db, "simtime")
    assert _order(client, kitchen, headers).json()["bill"]["placed_at"].endswith("+00:00")
    assert client.get("/api/orders/mine", headers=headers).json()["orders"][0]["placed_at"].endswith("+00:00")


def test_counter_order_uses_gst_from_settings(client, kitchen):
    made = client.post("/api/orders", headers=kitchen["admin"], json={
        "daily_menu_id": kitchen["menu_id"], "customer_name": "Walk-in", "items": [{"dish_id": kitchen["dishes"][2], "quantity": 5}],
    })
    order = client.get(f"/api/orders/{made.json()['order_id']}", headers=kitchen["admin"]).json()
    assert (order["gst_rate_percent"], order["gst"], order["total_amount"]) == (5.0, 5.0, 105.0)


def test_live_price_is_fixed_once_customers_ordered(db, client, kitchen):
    _, headers = _customer(db, "simprice")
    url = f"/api/menu/dish/{kitchen['dishes'][0]}/price"
    assert client.put(url, headers=kitchen["admin"], json={"unit_price": 61}).status_code == 200
    _order(client, kitchen, headers)
    assert client.put(url, headers=kitchen["admin"], json={"unit_price": 99}).status_code == 409


def test_undeliverable_orders_are_refused(db, client, kitchen):
    _, headers = _customer(db, "simbad")
    for bad in ({"customer_phone": "12345678"}, {"customer_phone": "+1234567890123456789"}, {"delivery_address": "   "},
                {"delivery_address": "x"}, {"customer_name": "a\u0000b"}, {"notes": "\u0000"},
                {"items": [{"dish_id": kitchen["dishes"][0], "quantity": 500}] * 3}):
        assert _order(client, kitchen, headers, **bad).status_code == 422, bad


def test_refund_can_be_requested_once_and_not_after_delivery(db, client, kitchen):
    _, headers = _customer(db, "simrefund")
    order_id = _order(client, kitchen, headers).json()["order_id"]
    pay = {"payment_status": "paid", "payment_provider": "cash"}
    client.post(f"/api/orders/{order_id}/payment", headers=kitchen["admin"], json=pay)
    mine = lambda: next(o for o in client.get("/api/orders/mine", headers=headers).json()["orders"] if o["id"] == order_id)
    assert mine()["can_refund"] is True
    assert client.post(f"/api/orders/mine/{order_id}/refund", headers=headers, json={"reason": "cold"}).status_code == 200
    assert client.post(f"/api/orders/mine/{order_id}/refund", headers=headers, json={"reason": "again"}).status_code == 409
    client.post(f"/api/orders/{order_id}/refund", headers=kitchen["admin"], json={"refund_status": "processed", "refund_amount": 89.08})
    after = mine()
    assert (after["refund_reason"], after["refund_amount"], after["payment_status"]) == ("cold", 89.08, "refunded")
    assert after["can_cancel"] is False and after["can_refund"] is False

    delivered = _order(client, kitchen, headers, (0, 0, 1, 0)).json()["order_id"]
    client.post(f"/api/orders/{delivered}/payment", headers=kitchen["admin"], json=pay)
    for status in ("confirmed", "out_for_delivery", "delivered"):
        assert client.post(f"/api/orders/{delivered}/status", headers=kitchen["admin"], json={"status": status}).status_code == 200
    assert client.get("/api/orders/mine", headers=headers).json()["orders"][0]["can_refund"] is False


def test_lock_stops_cancellation_and_alerts_admin_about_shortage(db, client, kitchen):
    _, headers = _customer(db, "simlock")
    order_id = _order(client, kitchen, headers, (3, 0, 0, 0)).json()["order_id"]
    assert client.post("/api/orders/lock", headers=kitchen["admin"], json={"daily_menu_id": kitchen["menu_id"]}).status_code == 200
    assert client.post(f"/api/orders/{order_id}/confirm", headers=kitchen["admin"]).status_code == 200
    assert client.post(f"/api/orders/mine/{order_id}/cancel", headers=headers, json={}).status_code == 409
    alerts = client.get("/api/notifications/", headers=kitchen["admin"]).json()["notifications"]
    assert any(a["title"] == "Shortage Alert" and "0.200 kg" in a["message"] for a in alerts)
    # A refused late order must leave nothing locked or half-saved.
    count = db.query(Order).count()
    assert _order(client, kitchen, headers, (0, 1, 0, 0)).status_code == 409
    assert db.query(Order).count() == count


@pytest.mark.parametrize("notes,warned", [
    ("peanut", True), ("Peanuts, cashew", True), ("allergic to groundnut and milk", True), ("nuts", True),
    ("coconut", False), ("none", False), ("", False),
])
def test_allergy_words_are_understood_and_shown_to_the_kitchen(db, client, kitchen, notes, warned):
    user, headers = _customer(db, "simallergy")
    client.put("/api/customer/profile", headers=headers, json={"allergy_notes": notes})
    warnings = client.get("/api/customer/allergy-warnings", headers=headers).json()["warnings"]
    assert (str(kitchen["dishes"][1]) in warnings) is warned
    order_id = _order(client, kitchen, headers).json()["order_id"]
    cards = client.get(f"/api/orders/service/{kitchen['menu_id']}", headers=kitchen["admin"]).json()["orders"]
    assert next(card for card in cards if card["id"] == order_id)["allergy_notes"] == notes


def test_page_scripts_share_one_ui_helper_object():
    """components.js loads after api.js and must not drop api.js's helpers."""
    from pathlib import Path

    scripts = Path(__file__).resolve().parents[2] / "frontend" / "js"
    components = (scripts / "components.js").read_text(encoding="utf-8")
    assert "orderStatusText" in (scripts / "api.js").read_text(encoding="utf-8")
    assert "window.ui = Object.assign(window.ui || {}" in components
    assert "window.ui = {" not in components
