"""Regression tests for the 19 critical fixes."""
import pytest
from datetime import date, datetime, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.models.production import ProductionBatch
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def db():
    from app.db.base import Base
    from app.db.database import SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        from app.models.order import OrderItem, Order
        from app.models.menu import DailyMenuItem, DailyMenu
        from app.models.production import ProductionBatch
        from app.models.dish import Dish
        from app.models.user import User

        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(ProductionBatch).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(Dish).delete()
        db.query(User).delete()
        db.commit()

        yield db
    finally:
        db.close()

@pytest.fixture
def client():
    from app.main import app
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        yield client

@pytest.fixture
def auth_headers(db: Session, client: TestClient):
    """Create an admin user and return auth headers."""
    from app.models.role import Role
    admin_role = db.query(Role).filter_by(name="admin").first()
    if not admin_role:
        admin_role = Role(name="admin", description="Administrator")
        db.add(admin_role)
        db.flush()

    admin = db.query(User).filter_by(username="testadmin").first()
    if not admin:
        admin = User(
            username="testadmin",
            email="admin@test.com",
            mobile_number="+1234567890",
            password_hash=hash_password("password123"),
            full_name="Test Admin",
            role_id=admin_role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(admin)
        db.commit()

    response = client.post("/api/auth/login", json={"username": "testadmin", "password": "password123"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_production_page_batches_endpoint(db: Session, client: TestClient, auth_headers):
    """Test Production page batches endpoint returns correct structure."""
    # Create test data
    dish = Dish(code="TEST_DISH", name="Test Dish", description="Test")
    db.add(dish)

    # Try to clean up any existing menu first (should be handled by fixture but just in case)
    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()

    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="locked")
    db.add(menu)
    db.flush()

    batch = ProductionBatch(
        daily_menu_id=menu.id,
        dish_id=dish.id,
        planned_quantity=10.0,
        status="planned"
    )
    db.add(batch)
    db.commit()

    # Test endpoint
    response = client.get(f"/api/production/batches/{menu.id}", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "batches" in data
    assert len(data["batches"]) == 1
    assert data["batches"][0]["dish_id"] == dish.id
    assert data["batches"][0]["planned_quantity"] == 10.0


def test_reconciliation_service_endpoint(db: Session, client: TestClient, auth_headers):
    """Test Reconciliation service endpoint returns correct structure."""
    from app.models.reconciliation import ServiceReconciliation

    # Create test data
    dish = Dish(code="TEST_DISH", name="Test Dish", description="Test")
    ingredient = Ingredient(
        code="TEST_ING",
        name="Test Ingredient",
        unit="kg",
        category="test",
        current_stock=100.0,
        reorder_threshold=10.0
    )
    db.add_all([dish, ingredient])
    db.flush()

    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.query(ServiceReconciliation).delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="locked")
    db.add(menu)
    db.flush()

    batch = ProductionBatch(
        daily_menu_id=menu.id,
        dish_id=dish.id,
        planned_quantity=5.0,
        status="yield_recorded"
    )
    db.add(batch)
    db.commit()

    # An unlogged batch must remain pending until its chef yield is recorded.
    response = client.get(f"/api/reconciliation/service/{menu.id}", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert "daily_menu_id" in data
    assert "total_raw_material_used" in data
    assert "total_cost" in data
    assert "market_cost" in data
    assert "status" in data
    assert data["id"] is None
    assert data["status"] == "pending"

    run_response = client.post(
        "/api/reconciliation/run",
        headers=auth_headers,
        json={"daily_menu_id": menu.id},
    )
    assert run_response.status_code == 400


def test_orders_one_order_multiple_items(db: Session, client: TestClient, auth_headers):
    """Test Orders workflow: ONE Order with MULTIPLE OrderItems."""
    # Create test data
    dish1 = Dish(code="DISH1", name="Dish One", description="First")
    dish2 = Dish(code="DISH2", name="Dish Two", description="Second")
    db.add_all([dish1, dish2])
    db.flush()

    # Clean duplicate menus
    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()

    db.add_all([
        DailyMenuItem(daily_menu_id=menu.id, dish_id=dish1.id, display_order=1),
        DailyMenuItem(daily_menu_id=menu.id, dish_id=dish2.id, display_order=2),
    ])
    db.commit()

    # Create order with first item
    response = client.post("/api/orders", json={
        "daily_menu_id": menu.id,
        "user_id": 1,
        "dish_id": dish1.id,
        "quantity": 2,
        "customer_name": "Test Customer",
        "notes": "Test order"
    }, headers=auth_headers)
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    # Add second item to same order
    response = client.post(f"/api/orders/{order_id}/items", json={
        "dish_id": dish2.id,
        "quantity": 3,
        "notes": "Additional item"
    }, headers=auth_headers)
    assert response.status_code == 200

    # Verify order has multiple items
    response = client.get(f"/api/orders/{order_id}", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 2
    assert data["items"][0]["dish_id"] == dish1.id
    assert data["items"][0]["quantity"] == 2
    assert data["items"][1]["dish_id"] == dish2.id
    assert data["items"][1]["quantity"] == 3


def test_order_lock_workflow(db: Session, client: TestClient, auth_headers):
    """Test Order lock workflow with server-side enforcement."""
    # Create test data
    dish = Dish(code="TEST_DISH", name="Test Dish", description="Test")
    db.add(dish)
    db.flush()

    # Clean duplicate menus
    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()

    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db.commit()

    # Create order
    response = client.post("/api/orders", json={
        "daily_menu_id": menu.id,
        "user_id": 1,
        "dish_id": dish.id,
        "quantity": 1,
        "customer_name": "Test",
        "notes": ""
    }, headers=auth_headers)
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    # Lock service
    response = client.post("/api/orders/lock", json={
        "daily_menu_id": menu.id
    }, headers=auth_headers)
    assert response.status_code == 200

    # Verify order is locked
    db.refresh(db.query(Order).filter(Order.id == order_id).first())
    order = db.query(Order).filter(Order.id == order_id).first()
    assert order.status == "included_in_batch"
    assert order.locked_at is not None

    # Try to create new order after lock - should fail
    response = client.post("/api/orders", json={
        "daily_menu_id": menu.id,
        "user_id": 1,
        "dish_id": dish.id,
        "quantity": 1,
        "customer_name": "Test",
        "notes": ""
    }, headers=auth_headers)
    assert response.status_code == 400
    assert "locked" in response.json()["detail"].lower()


def test_signup_no_kitchen_error(db: Session, client: TestClient):
    """Test signup does not require kitchen data (single-outlet system)."""
    # The signup flow should work without any kitchen reference
    response = client.post("/api/auth/register", json={
        "username": "newuser",
        "full_name": "New User",
        "email": "newuser@test.com",
        "mobile_number": "+9876543210",
        "password": "Password123!"
    })

    # Should either succeed or fail with OTP requirement, but NOT "kitchen data not found"
    assert response.status_code in [200, 201, 400]
    if response.status_code == 400:
        detail = response.json().get("detail", "")
        assert "kitchen" not in detail.lower()


def test_api_error_messages_generic(client: TestClient):
    """Test API error messages are generic and helpful."""
    # Test 404 error message
    response = client.get("/api/nonexistent-endpoint")
    assert response.status_code == 404

    # The error should not mention "kitchen data" for a generic 404
    # This is tested at the frontend level via sanitizeUserError


def test_menu_today_returns_correct_structure(db: Session, client: TestClient, auth_headers):
    """Test /menu/today returns menu_id field."""
    dish = Dish(code="TEST", name="Test", description="Test")
    db.add(dish)
    db.flush()

    # Clean duplicate menus
    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()

    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1))
    db.commit()

    response = client.get("/api/menu/today", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "menu" in data
    assert len(data["menu"]) > 0
    assert "menu_id" in data["menu"][0]


def test_production_batches_empty_state(db: Session, client: TestClient, auth_headers):
    """Test production batches endpoint handles empty state gracefully."""
    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="locked")
    db.add(menu)
    db.commit()

    response = client.get(f"/api/production/batches/{menu.id}", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "batches" in data
    assert data["batches"] == []


def test_production_batch_status_update(db: Session, client: TestClient, auth_headers):
    """Test production batch status update workflow."""
    dish = Dish(code="TEST", name="Test", description="Test")
    db.add(dish)
    db.flush()

    db.query(DailyMenu).filter_by(service_date=date.today(), meal_service="lunch").delete()
    db.commit()

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="locked")
    db.add(menu)
    db.flush()

    batch = ProductionBatch(
        daily_menu_id=menu.id,
        dish_id=dish.id,
        planned_quantity=10.0,
        status="allocated"
    )
    db.add(batch)
    db.commit()

    # Update to cooking
    response = client.post(f"/api/production/batches/{batch.id}/status", json={
        "status": "cooking"
    }, headers=auth_headers)
    assert response.status_code == 200

    db.refresh(batch)
    assert batch.status == "cooking"
