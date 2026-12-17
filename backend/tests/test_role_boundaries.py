"""Role boundary regression tests.

Customers and front-of-house staff must never reach kitchen management,
sales, refund, pricing or other customers' data.
"""
from datetime import date

import pytest

from app.core.security import create_access_token, hash_password
from app.models.dish import Dish
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.models.role import Role
from app.models.user import User


def _user(db, username: str, role_name: str) -> User:
    role = db.query(Role).filter(Role.name == role_name).first()
    if role is None:
        role = Role(name=role_name, description=role_name.title())
        db.add(role)
        db.flush()
    user = User(
        username=username,
        email=f"{username}@example.com",
        mobile_number=f"+919811{sum(map(ord, username)) % 1000000:06d}",
        password_hash=hash_password("StrongPass!123"),
        full_name=username.title(),
        role_id=role.id,
        is_active=True,
        otp_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.username, token_version=user.token_version)}"}


def _order_for(db, owner: User) -> Order:
    dish = Dish(code="RB-IDLI", name="RB Idli", description="Idli", is_active=True)
    db.add(dish)
    db.flush()
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()
    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id))
    order = Order(daily_menu_id=menu.id, user_id=owner.id, customer_name=owner.full_name, notes="", status="pending")
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=1, notes=""))
    db.commit()
    db.refresh(order)
    return order


STAFF_ONLY = [
    ("get", "/api/orders/sales/ledger", None),
    ("get", "/api/orders/{order_id}", None),
    ("get", "/api/orders/{order_id}/invoice", None),
    ("post", "/api/orders/{order_id}/status", {"status": "cancelled"}),
    ("post", "/api/orders/{order_id}/confirm", {}),
    ("post", "/api/orders/{order_id}/payment", {"payment_status": "paid"}),
    ("post", "/api/orders/{order_id}/refund", {"amount": 1, "reason": "x"}),
    ("post", "/api/orders/lock", {}),
    ("post", "/api/orders/unlock", {}),
    ("post", "/api/orders/{order_id}/lock", {}),
    ("post", "/api/orders/predict", {}),
    ("get", "/api/orders/service/{menu_id}", None),
    ("post", "/api/menu/open", {"dish_ids": []}),
    ("post", "/api/menu/save", {"menu_items": []}),
    ("put", "/api/menu/dish/1/price", {"unit_price": "1.00"}),
    ("get", "/api/notifications/order-outbox", None),
    ("post", "/api/notifications/order-outbox/1/retry", {}),
    ("get", "/api/dashboard/summary", None),
    ("get", "/api/support/tickets", None),
    ("get", "/api/contact", None),
    ("get", "/api/settings/operational", None),
    ("get", "/api/policies/admin", None),
    ("get", "/api/inventory/stock", None),
    ("get", "/api/sop/dishes", None),
    ("post", "/api/auth/admin/provision", {"username": "sneaky", "full_name": "Sneaky Admin", "mobile_number": "+919800000001", "email": "sneaky@example.com", "password": "StrongPass!12345", "role": "admin", "email_otp": "123456"}),
    ("post", "/api/auth/admin/request-otp", {}),
]


@pytest.mark.parametrize("method,path,body", STAFF_ONLY)
def test_customer_cannot_reach_staff_endpoints(db, client, method, path, body):
    customer = _user(db, "boundarycustomer", "customer")
    order = _order_for(db, customer)
    url = path.format(order_id=order.id, menu_id=order.daily_menu_id)
    kwargs = {"headers": _headers(customer)}
    if body is not None:
        kwargs["json"] = body
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code in (401, 403), f"{method.upper()} {url} -> {response.status_code}: {response.text[:200]}"


def test_customer_cannot_read_another_customers_order_or_invoice(db, client):
    owner = _user(db, "ordowner", "customer")
    other = _user(db, "ordother", "customer")
    order = _order_for(db, owner)
    headers = _headers(other)
    assert client.get(f"/api/orders/mine/{order.id}/invoice", headers=headers).status_code in (403, 404)
    assert client.post(f"/api/orders/mine/{order.id}/cancel", headers=headers, json={}).status_code in (403, 404)
    assert client.post(f"/api/orders/mine/{order.id}/refund", headers=headers, json={"reason": "x"}).status_code in (403, 404, 422)
    mine = client.get("/api/orders/mine", headers=headers)
    assert mine.status_code == 200
    assert all(item.get("id") != order.id for item in mine.json().get("orders", []))


def test_customer_still_sees_public_menu_and_own_orders(db, client):
    customer = _user(db, "happycustomer", "customer")
    _order_for(db, customer)
    headers = _headers(customer)
    assert client.get("/api/menu/today").status_code == 200
    mine = client.get("/api/orders/mine", headers=headers)
    assert mine.status_code == 200, mine.text


def test_dish_image_upload_rejects_mismatched_content(db, client):
    admin = _user(db, "imageadmin", "admin")
    dish = Dish(code="RB-IMG", name="RB Image Dish", description="x", is_active=True)
    db.add(dish)
    db.commit()
    response = client.post(
        f"/api/sop/dish/{dish.id}/image",
        headers=_headers(admin),
        files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")},
    )
    assert response.status_code == 422, response.text
