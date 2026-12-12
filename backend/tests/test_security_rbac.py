import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.base import Base
from app.db.database import SessionLocal, engine
from app.main import app
from app.models.role import Role
from app.models.user import User


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(User).delete()
        db.query(Role).delete()
        db.commit()
        yield db
    finally:
        db.close()


def _login(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    return response


def test_protected_endpoint_requires_auth(client):
    response = client.get("/api/inventory/stock")
    assert response.status_code == 401


def test_admin_can_access_inventory_and_sop(client, db_session):
    role = Role(name="admin", description="Administrator")
    db_session.add(role)
    db_session.flush()
    db_session.add(
        User(
            username="opsadmin",
            email="opsadmin@example.com",
            password_hash=hash_password("admin123"),
            full_name="Ops Admin",
            role_id=role.id,
            is_active=True,
        )
    )
    db_session.commit()

    login = _login(client, "opsadmin", "admin123")
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    stock = client.get("/api/inventory/stock", headers=headers)
    assert stock.status_code == 200

    response = client.get("/api/sop/dishes", headers=headers)
    assert response.status_code == 200


def test_staff_cannot_access_manager_only_sop_endpoint(client, db_session):
    role = Role(name="staff", description="Staff")
    db_session.add(role)
    db_session.flush()
    db_session.add(
        User(
            username="kitchenstaff",
            email="staff@example.com",
            password_hash=hash_password("admin123"),
            full_name="Kitchen Staff",
            role_id=role.id,
            is_active=True,
        )
    )
    db_session.commit()

    login = _login(client, "kitchenstaff", "admin123")
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.get("/api/sop/dishes", headers=headers)
    assert response.status_code == 403


def test_login_rate_limit_blocks_repeated_bad_passwords(client):
    for _ in range(5):
        response = client.post(
            "/api/auth/login",
            json={"username": "not-a-user", "password": "wrong-password"},
        )
        assert response.status_code == 401

    limited = client.post(
        "/api/auth/login",
        json={"username": "not-a-user", "password": "wrong-password"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_login_succeeds_when_a_stale_session_cookie_exists(client):
    client.cookies.set("annapoorani_session", "stale-invalid-session")

    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["user"]["username"] == "admin"


def test_logout_revokes_existing_access_token(client):
    login = _login(client, "admin", "admin123")
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    logout = client.post("/api/auth/logout", headers=headers)
    protected = client.get("/api/sop/dishes", headers=headers)

    assert logout.status_code == 200
    assert protected.status_code == 401


def test_cookie_session_requires_csrf_for_writes_and_preserves_bearer_login(client):
    login = _login(client, "admin", "admin123")

    assert login.status_code == 200
    assert login.json()["access_token"]
    session_cookie = login.cookies.get("annapoorani_session")
    csrf_cookie = login.cookies.get("annapoorani_csrf")
    assert session_cookie
    assert csrf_cookie
    assert login.headers["set-cookie"].lower().find("annapoorani_session=") >= 0
    assert "httponly" in login.headers["set-cookie"].lower()
    assert login.headers["cache-control"] == "no-store"

    cookie_session = client.get("/api/auth/session")
    assert cookie_session.status_code == 200
    assert cookie_session.json()["user"]["username"] == "admin"
    assert cookie_session.headers["cache-control"] == "no-store"

    missing_csrf = client.post("/api/auth/logout")
    assert missing_csrf.status_code == 403
    invalid_csrf = client.post("/api/auth/logout", headers={"X-CSRF-Token": "invalid"})
    assert invalid_csrf.status_code == 403

    logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_cookie})
    assert logout.status_code == 200
    assert client.get("/api/auth/session").status_code == 401


def test_csrf_signature_rejects_tampered_tokens():
    from app.core.security import create_csrf_token, verify_csrf_token

    token = create_csrf_token()
    assert verify_csrf_token(token)
    assert not verify_csrf_token(token + "tampered")
    assert not verify_csrf_token("malformed")


def test_public_order_honeypot_is_rejected(client):
    response = client.post("/api/orders/public", json={
        "daily_menu_id": 1,
        "customer_name": "Test Customer",
        "customer_phone": "+12025550123",
        "website_url": "https://spam.invalid",
        "items": [{"dish_id": 1, "quantity": 1}],
    })

    assert response.status_code == 422


def test_public_order_rate_limit_blocks_repeated_submissions(client, monkeypatch):
    from app.api.orders import public_order_limiter

    monkeypatch.setattr(public_order_limiter, "limit", 3)
    payload = {
        "daily_menu_id": 999999,
        "customer_name": "Test Customer",
        "customer_phone": "+12025550123",
        "items": [{"dish_id": 1, "quantity": 1}],
        "policy_accepted": True,
    }

    for _ in range(3):
        assert client.post("/api/orders/public", json=payload).status_code == 409

    limited = client.post("/api/orders/public", json=payload)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_operational_settings_are_protected_and_do_not_return_secrets(client, db_session):
    role = Role(name="admin", description="Administrator")
    db_session.add(role)
    db_session.flush()
    db_session.add(User(
        username="settingsadmin",
        email="settingsadmin@example.com",
        password_hash=hash_password("admin123"),
        full_name="Settings Admin",
        role_id=role.id,
        is_active=True,
    ))
    db_session.commit()

    login = _login(client, "settingsadmin", "admin123")
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    settings = client.get("/api/settings/operational", headers=headers)
    assert settings.status_code == 200
    assert "secret_key" not in settings.text.lower()
    assert "dish prices, taxes, and delivery fees" in settings.json()["pending_owner_inputs"]
