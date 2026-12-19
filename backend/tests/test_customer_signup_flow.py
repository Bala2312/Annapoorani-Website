"""Customer sign-up (email code -> profile -> account), admin login without MFA,
the "packed" order step, and the Cloudflare mailer binding."""
import asyncio
import re

import pytest

from app.api import auth as auth_api
from app.core.security import hash_password
from app.models.customer_profile import CustomerAddress, CustomerProfile
from app.models.user import User
from app.services.email_service import EmailService
from test_role_boundaries import _headers, _user

EMAIL = "newcustomer@example.com"
MOBILE = "+919876543210"


def _profile(token, **overrides):
    payload = {
        "signup_token": token,
        "full_name": "Lakshmi Priya",
        "username": "lakshmi_p",
        "password": "Ab1$xy",
        "confirm_password": "Ab1$xy",
        "alternate_phone": "9123456780",
        "address_label": "Home",
        "house_flat": "12B",
        "street": "Gandhi Street",
        "area": "T. Nagar",
        "city": "Chennai",
        "pin_code": "600017",
        "landmark": "Opposite temple",
        "delivery_instructions": "Ring the bell",
        "dietary_preferences": "Pure veg, Jain",
        "allergy_notes": "peanuts",
        "spice_level": 1,
        "order_email_notifications": True,
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def sent_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(EmailService, "is_configured", staticmethod(lambda worker_env=None: True))
    monkeypatch.setattr(EmailService, "send_email", lambda **kwargs: sent.append(kwargs))
    return sent


def _code(sent):
    return re.search(r"\b(\d{6})\b", sent[-1]["body"]).group(1)


def test_customer_signup_full_flow(db, client, sent_emails):
    start = client.post("/api/auth/customer/signup/start", json={"email": EMAIL, "mobile_number": MOBILE})
    assert start.status_code == 200, start.text
    assert sent_emails[-1]["recipient"] == EMAIL
    assert "Sri Annapoorani" in sent_emails[-1]["html_body"]

    wrong = client.post("/api/auth/customer/signup/verify", json={"email": EMAIL, "mobile_number": MOBILE, "otp": "000000"})
    assert wrong.status_code == 400
    verified = client.post(
        "/api/auth/customer/signup/verify",
        json={"email": EMAIL, "mobile_number": MOBILE, "otp": _code(sent_emails)},
    )
    assert verified.status_code == 200, verified.text
    token = verified.json()["signup_token"]

    assert client.get("/api/auth/customer/username-available", params={"username": "lakshmi_p"}).json()["available"] is True

    mismatch = client.post("/api/auth/customer/signup/complete", json=_profile(token, confirm_password="Ab1$xz"))
    assert mismatch.status_code == 422
    for weak in ["Ab1xyz", "ab1$xy", "AB1$XY", "Abc$xy", "Ab 1$xy", "A1$b"]:
        response = client.post("/api/auth/customer/signup/complete", json=_profile(token, password=weak, confirm_password=weak))
        assert response.status_code == 422, weak

    done = client.post("/api/auth/customer/signup/complete", json=_profile(token))
    assert done.status_code == 200, done.text
    assert done.json()["user"]["role"] == "customer"
    assert "annapoorani_session" in done.headers.get("set-cookie", "") or done.json()["access_token"]

    user = db.query(User).filter(User.email == EMAIL).one()
    assert user.mobile_number == MOBILE and user.username == "lakshmi_p"
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == user.id).one()
    assert "Jain" in profile.dietary_preferences and "Mild" in profile.dietary_preferences
    address = db.query(CustomerAddress).filter(CustomerAddress.user_id == user.id).one()
    assert (address.house_flat, address.pin_code, address.landmark, address.is_default) == ("12B", "600017", "Opposite temple", True)

    # The same email or phone cannot sign up twice, and the token cannot be reused.
    client.cookies.clear()
    again = client.post("/api/auth/customer/signup/complete", json=_profile(token, username="someone_else"))
    assert again.status_code == 409
    assert client.post("/api/auth/customer/signup/start", json={"email": EMAIL, "mobile_number": "+919000000001"}).status_code == 409

    login = client.post("/api/auth/login", json={"username": "lakshmi_p", "password": "Ab1$xy"})
    assert login.status_code == 200 and login.json()["user"]["role"] == "customer"


def test_signup_rejects_forged_token(client):
    response = client.post("/api/auth/customer/signup/complete", json=_profile("x" * 40))
    assert response.status_code == 401


def test_staff_cannot_sign_up_here(client, sent_emails):
    # There is no way to pick a role on this flow; everything it creates is a customer.
    assert "role" not in auth_api.CustomerSignupComplete.model_fields
    assert "account_type" not in auth_api.CustomerSignupComplete.model_fields


def test_admin_with_mfa_enabled_logs_straight_in(db, client, monkeypatch):
    monkeypatch.setattr(auth_api, "ADMIN_MFA_REQUIRED", False)
    admin = _user(db, "boss_admin", "admin")
    admin.mfa_enabled = True
    db.commit()
    response = client.post("/api/auth/login", json={"username": "boss_admin", "password": "StrongPass!123"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert "challenge_token" not in body
    assert body["user"]["role"] == "admin"


def test_accept_then_packed_sends_order_out_for_delivery(db, client):
    from test_role_boundaries import _order_for

    admin = _user(db, "pack_admin", "admin")
    customer = _user(db, "pack_customer", "customer")
    order = _order_for(db, customer)
    order.status = "placed"
    db.commit()
    accepted = client.post(f"/api/orders/{order.id}/confirm", headers=_headers(admin))
    assert accepted.status_code == 200, accepted.text
    packed = client.post(f"/api/orders/{order.id}/status", json={"status": "out_for_delivery"}, headers=_headers(admin))
    assert packed.status_code == 200, packed.text
    mine = client.get("/api/orders/mine", headers=_headers(customer)).json()["orders"]
    assert mine[0]["status"] == "out_for_delivery"
    assert "total_amount" in mine[0]
    assert client.post(f"/api/orders/{order.id}/status", json={"status": "delivered"}, headers=_headers(admin)).status_code == 200


def test_top_dishes_is_public(client):
    response = client.get("/api/menu/top")
    assert response.status_code == 200
    assert isinstance(response.json()["top"], list)


def test_mailer_binding_is_used_on_cloudflare(monkeypatch):
    from app.core import config

    calls = []

    class FakeResponse:
        status = 200

        async def text(self):
            return "ok"

    class FakeMailer:
        async def fetch(self, url, init):
            calls.append((url, init))
            return FakeResponse()

    class Env:
        MAILER = FakeMailer()

    import sys
    import types

    js = types.ModuleType("js")
    js.Object = types.SimpleNamespace(fromEntries=dict)
    pyodide = types.ModuleType("pyodide")
    ffi = types.ModuleType("pyodide.ffi")
    ffi.to_js = lambda value, dict_converter=None: value
    monkeypatch.setitem(sys.modules, "js", js)
    monkeypatch.setitem(sys.modules, "pyodide", pyodide)
    monkeypatch.setitem(sys.modules, "pyodide.ffi", ffi)
    monkeypatch.setattr(config, "CLOUDFLARE_WORKERS", True)

    assert EmailService.is_configured(Env()) is True
    assert EmailService.is_configured(None) is False
    asyncio.run(EmailService.send_email_async(recipient="a@b.com", subject="Hi", body="Code 123456", worker_env=Env()))
    url, init = calls[0]
    assert url.endswith("/send") and init["method"] == "POST" and '"a@b.com"' in init["body"]
