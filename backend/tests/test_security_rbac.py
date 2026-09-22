import pytest
from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.db.base import Base
from backend.app.db.database import SessionLocal, engine
from backend.app.main import app
from backend.app.models.role import Role
from backend.app.models.user import User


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
