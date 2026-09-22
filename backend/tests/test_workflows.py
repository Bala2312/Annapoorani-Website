from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.app.db.database import SessionLocal
from backend.app.main import app
from backend.app.models.dish import Dish
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.services.menu_service import MenuService


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_login_returns_access_token(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert "access_token" in payload
    assert payload["user"]["username"] == "admin"


def test_inventory_endpoint_returns_stock_items(client):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.get("/api/inventory/stock", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert "items" in payload
    assert len(payload["items"]) > 0
    assert payload["items"][0]["sku"]


def test_menu_endpoint_returns_dishes(client):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.get("/api/menu/today", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert "menu" in payload
    assert len(payload["menu"]) > 0
    assert payload["menu"][0]["dish_name"]


def test_save_menu_updates_existing_service_menu_without_duplicate_records():
    db = SessionLocal()
    try:
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()

        existing_dish_1 = Dish(code="DISH_A", name="Dish A", description="first dish")
        existing_dish_2 = Dish(code="DISH_B", name="Dish B", description="second dish")
        existing_dish_3 = Dish(code="DISH_C", name="Dish C", description="third dish")
        db.add_all([existing_dish_1, existing_dish_2, existing_dish_3])
        db.flush()

        menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
        db.add(menu)
        db.flush()
        db.add_all([
            DailyMenuItem(daily_menu_id=menu.id, dish_id=existing_dish_1.id, display_order=1),
            DailyMenuItem(daily_menu_id=menu.id, dish_id=existing_dish_2.id, display_order=2),
        ])
        db.commit()

        MenuService.save_menu(db, [{"dish_id": existing_dish_3.id}])

        saved_menus = db.query(DailyMenu).filter(DailyMenu.service_date == date.today(), DailyMenu.meal_service == "lunch").all()
        assert len(saved_menus) == 1
        assert [item.dish_id for item in saved_menus[0].items] == [existing_dish_3.id]
    finally:
        db.close()
