"""Open service -> customers order at the admin's prices -> lock -> predict.

Reproduces Bala's Dec 21 2026 report: online ordering was switched off in
Settings, so after "Open service" the customer checkout kept saying online
orders were closed. Opening a service now switches online ordering on.
"""
import json

from app.models.business_config import BusinessSetting
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.recipe import RecipeSOP


def _admin_headers(client):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_open_service_lets_customers_order_at_admin_prices_and_predicts_from_sop(db, client, monkeypatch):
    from app.api import menu as menu_api
    from app.core import config

    # Behave like the live site: production rules, ordering switched off in Settings.
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "PUBLIC_ORDERING_ENABLED", True)
    monkeypatch.setattr(menu_api, "PUBLIC_ORDERING_ENABLED", True)
    db.add(BusinessSetting(key="operational", value=json.dumps({
        "public_ordering_enabled": False,
        "payment_mode": "manual",
        "order_confirmation_mode": "manual",
        "gst_rate": 5,
    })))
    rice = Ingredient(code="T_RICE", name="Rice", unit="kg", category="grain", current_stock=10, reorder_threshold=1)
    dal = Ingredient(code="T_DAL", name="Urad dal", unit="kg", category="pulse", current_stock=10, reorder_threshold=1)
    idli = Dish(code="T_IDLI", name="Idli", description="test")
    dosa = Dish(code="T_DOSA", name="Dosa", description="test")
    hidden = Dish(code="T_VADA", name="Vada", description="not enabled")
    db.add_all([rice, dal, idli, dosa, hidden])
    db.flush()
    db.add_all([
        RecipeSOP(dish_id=idli.id, ingredient_id=rice.id, quantity_per_base_unit=0.05, base_unit_count=1, version_number=1),
        RecipeSOP(dish_id=idli.id, ingredient_id=dal.id, quantity_per_base_unit=0.02, base_unit_count=1, version_number=1),
        RecipeSOP(dish_id=dosa.id, ingredient_id=rice.id, quantity_per_base_unit=0.1, base_unit_count=1, version_number=1),
        RecipeSOP(dish_id=hidden.id, ingredient_id=dal.id, quantity_per_base_unit=0.1, base_unit_count=1, version_number=1),
    ])
    db.commit()
    idli_id, dosa_id, hidden_id = idli.id, dosa.id, hidden.id
    headers = _admin_headers(client)

    assert client.get("/api/settings/public").json()["public_ordering_enabled"] is False

    opened = client.post("/api/menu/open", headers=headers, json={
        "menu_items": [{"dish_id": idli_id, "unit_price": 35}, {"dish_id": dosa_id, "unit_price": 65.5}],
        "meal_service": "lunch",
    })
    assert opened.status_code == 200, opened.text
    assert opened.json()["online_ordering"] == {"enabled": True, "changed": True}
    menu_id = opened.json()["menu_id"]

    # Customer view: online ordering on, exactly the enabled dishes, admin prices.
    client.cookies.clear()
    assert client.get("/api/settings/public").json()["public_ordering_enabled"] is True
    menu = client.get("/api/menu/today").json()["menu"]
    assert {item["dish_id"]: item["unit_price"] for item in menu} == {idli_id: 35.0, dosa_id: 65.5}
    assert all(item["status"] == "published" for item in menu)

    placed = client.post("/api/orders/public", json={
        "daily_menu_id": menu_id,
        "customer_name": "Sample Customer",
        "customer_phone": "+919876543210",
        "customer_email": "sample@example.com",
        "delivery_address": "12, Temple Street, Chennai 600001",
        "items": [{"dish_id": idli_id, "quantity": 4}, {"dish_id": dosa_id, "quantity": 2}],
        "policy_accepted": True,
    })
    assert placed.status_code == 200, placed.text
    assert placed.json()["bill"]["subtotal"] == 4 * 35 + 2 * 65.5

    refused = client.post("/api/orders/public", json={
        "daily_menu_id": menu_id,
        "customer_name": "Sample Customer",
        "customer_phone": "+919876543210",
        "items": [{"dish_id": hidden_id, "quantity": 1}],
        "policy_accepted": True,
    })
    assert refused.status_code == 409

    # Kitchen view: the order with customer and order details.
    orders = client.get(f"/api/orders/service/{menu_id}", headers=headers).json()["orders"]
    assert len(orders) == 1
    order = orders[0]
    assert order["customer_name"] == "Sample Customer"
    assert order["customer_phone"] == "+919876543210"
    assert order["customer_email"] == "sample@example.com"
    assert order["delivery_address"] == "12, Temple Street, Chennai 600001"
    assert {item["dish_name"]: (item["quantity"], item["unit_price"]) for item in order["items"]} == {
        "Idli": (4, 35.0),
        "Dosa": (2, 65.5),
    }

    # Lock, then predict: SOP quantity x ordered quantity.
    assert client.post("/api/orders/lock", headers=headers, json={"daily_menu_id": menu_id}).status_code == 200
    prediction = client.post("/api/orders/predict", headers=headers, json={"daily_menu_id": menu_id})
    assert prediction.status_code == 200, prediction.text
    by_name = {row["ingredient_name"]: row["baseline_quantity"] for row in prediction.json()["predictions"]}
    assert by_name == {"Rice": round(4 * 0.05 + 2 * 0.1, 4), "Urad dal": round(4 * 0.02, 4)}


def test_open_service_reports_why_online_orders_stay_off(db, client, monkeypatch):
    from app.api import menu as menu_api
    from app.core import config

    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "PUBLIC_ORDERING_ENABLED", True)
    monkeypatch.setattr(menu_api, "PUBLIC_ORDERING_ENABLED", True)
    db.add(BusinessSetting(key="operational", value=json.dumps({
        "public_ordering_enabled": False,
        "payment_mode": "online",
        "order_confirmation_mode": "manual",
    })))
    rice = Ingredient(code="T_RICE2", name="Rice", unit="kg", category="grain", current_stock=10, reorder_threshold=1)
    dish = Dish(code="T_RICEBOWL", name="Rice bowl", description="test")
    db.add_all([rice, dish])
    db.flush()
    db.add(RecipeSOP(dish_id=dish.id, ingredient_id=rice.id, quantity_per_base_unit=0.1, base_unit_count=1, version_number=1))
    db.commit()

    opened = client.post("/api/menu/open", headers=_admin_headers(client), json={
        "menu_items": [{"dish_id": dish.id, "unit_price": 50}],
    })
    assert opened.status_code == 200
    assert opened.json()["online_ordering"]["enabled"] is False
    assert "manual payment" in opened.json()["online_ordering"]["reason"]
    assert client.get("/api/settings/public").json()["public_ordering_enabled"] is False
