import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.notification import Notification
from app.models.role import Role
from app.models.user import AdminMFAChallenge, PasswordResetToken, User


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def clean_db():
    db = SessionLocal()
    try:
        db.query(Notification).delete()
        db.query(PasswordResetToken).delete()
        db.query(AdminMFAChallenge).delete()
        db.query(User).delete()
        db.query(Role).delete()
        db.commit()
        yield db
    finally:
        db.close()


def test_normal_user_login(client, clean_db):
    role = Role(name="staff", description="Staff")
    clean_db.add(role)
    clean_db.flush()
    clean_db.add(
        User(
            username="staffuser",
            email="staff@example.com",
            mobile_number="+15550000001",
            password_hash=hash_password("StrongPass!123"),
            full_name="Staff User",
            role_id=role.id,
            is_active=True,
        )
    )
    clean_db.commit()

    response = client.post("/api/auth/login", json={"username": "staffuser", "password": "StrongPass!123"})
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "staffuser"


def test_invalid_login(client, clean_db):
    response = client.post("/api/auth/login", json={"username": "missinguser", "password": "wrongpw"})
    assert response.status_code == 401


def test_signup_validation_requires_valid_fields(client):
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "",
            "mobile_number": "abc",
            "email": "not-an-email",
            "password": "short",
        },
    )
    assert response.status_code == 422


def test_public_signup_cannot_create_staff_or_admin(client):
    for account_type in ("staff", "admin"):
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Blocked Account",
                "username": f"blocked-{account_type}",
                "mobile_number": "+15550000999",
                "email": f"blocked-{account_type}@example.com",
                "password": "StrongPass!123",
                "otp": "123456",
                "account_type": account_type,
            },
        )
        assert response.status_code == 403


def test_duplicate_user_is_rejected(client, clean_db):
    role = Role(name="staff", description="Staff")
    clean_db.add(role)
    clean_db.flush()
    clean_db.add(
        User(
            username="duplicateuser",
            email="duplicate@example.com",
            mobile_number="+15550000002",
            password_hash=hash_password("StrongPass!123"),
            full_name="Duplicate User",
            role_id=role.id,
            is_active=True,
        )
    )
    clean_db.commit()

    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Another User",
            "mobile_number": "+15550000002",
            "email": "duplicate@example.com",
            "password": "StrongPass!123",
            "username": "duplicateuser",
        },
    )
    assert response.status_code == 409


def test_otp_verification_flow_allows_account_activation(client, clean_db):
    response = client.post("/api/auth/send-otp", json={"mobile_number": "+15550000003"})
    assert response.status_code in {200, 202}
    payload = response.json()
    otp = payload.get("dev_otp") or payload.get("debug_otp") or payload.get("otp") or payload.get("data", {}).get("otp")
    assert otp is not None

    verify = client.post("/api/auth/verify-otp", json={"mobile_number": "+15550000003", "otp": otp})
    assert verify.status_code == 200, verify.text

    signup = client.post(
        "/api/auth/register",
        json={
            "full_name": "New User",
            "mobile_number": "+15550000003",
            "email": "newuser@example.com",
            "password": "StrongPass!123",
            "username": "newuser",
            "otp": otp,
            "account_type": "customer",
        },
    )
    assert signup.status_code == 200, signup.text
    assert signup.json()["user"]["role"] == "customer"


def test_notification_api_returns_current_users_notifications(client, clean_db):
    role = Role(name="staff", description="Staff")
    clean_db.add(role)
    clean_db.flush()
    user = User(
        username="notifyuser",
        email="notify@example.com",
        mobile_number="+15550000004",
        password_hash=hash_password("StrongPass!123"),
        full_name="Notify User",
        role_id=role.id,
        is_active=True,
    )
    clean_db.add(user)
    clean_db.flush()
    clean_db.add(Notification(user_id=user.id, category="info", title="Lunch update", message="Delivery is ready", entity_type="order", entity_id=1))
    clean_db.commit()

    login = client.post("/api/auth/login", json={"username": "notifyuser", "password": "StrongPass!123"})
    token = login.json()["access_token"]
    response = client.get("/api/notifications/", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert len(data["notifications"]) >= 1


def test_admin_login_and_rbac_still_work(client, clean_db):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    inventory = client.get("/api/inventory/stock", headers={"Authorization": f"Bearer {token}"})
    assert inventory.status_code == 200


def test_existing_workflow_login_protected_endpoints(client, clean_db):
    role = Role(name="staff", description="Staff")
    clean_db.add(role)
    clean_db.flush()
    clean_db.add(
        User(
            username="kitchenops",
            email="ops@example.com",
            mobile_number="+15550000005",
            password_hash=hash_password("StrongPass!123"),
            full_name="Kitchen Ops",
            role_id=role.id,
            is_active=True,
        )
    )
    clean_db.commit()

    login = client.post("/api/auth/login", json={"username": "kitchenops", "password": "StrongPass!123"})
    token = login.json()["access_token"]
    response = client.get("/api/dashboard/summary", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
