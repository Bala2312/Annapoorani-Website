from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.database import SessionLocal
from app.main import app
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.models.production import ProductionBatch, StockConsumption
from app.models.reconciliation import ServiceReconciliation
from app.models.recipe import RecipeSOP
from app.services.menu_service import MenuService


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
    db = SessionLocal()
    try:
        db.add(Ingredient(code="TEST_RICE", name="Test Rice", unit="kg", category="test", current_stock=5, reorder_threshold=1))
        db.commit()
    finally:
        db.close()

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
    assert payload["menu"] == []


def test_guest_order_open_lock_and_sop_recommendation_flow(client):
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    db = SessionLocal()
    try:
        dish = Dish(code="TEST_CURRY", name="Test Curry", description="Workflow test")
        ingredient = Ingredient(code="TEST_TOMATO", name="Test Tomato", unit="kg", category="test", current_stock=10, reorder_threshold=1)
        db.add_all([dish, ingredient])
        db.flush()
        db.add(RecipeSOP(
            dish_id=dish.id,
            ingredient_id=ingredient.id,
            quantity_per_base_unit=0.25,
            base_unit_count=1,
            version_number=1,
        ))
        menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="draft")
        db.add(menu)
        db.flush()
        db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1, unit_price=10))
        db.commit()
        menu_id, dish_id = menu.id, dish.id
    finally:
        db.close()

    open_response = client.post("/api/menu/open", headers=headers, json={"dish_ids": [dish_id]})
    assert open_response.status_code == 200
    assert open_response.json()["status"] == "published"
    client.cookies.clear()

    order_response = client.post("/api/orders/public", json={
        "daily_menu_id": menu_id,
        "customer_name": "Guest Customer",
        "customer_phone": "+1 555 123 4567",
        "items": [{"dish_id": dish_id, "quantity": 2}],
        "policy_accepted": True,
    })
    assert order_response.status_code == 200
    order_id = order_response.json()["order_id"]

    orders_response = client.get(f"/api/orders/service/{menu_id}", headers=headers)
    assert orders_response.status_code == 200
    guest_order = next(order for order in orders_response.json()["orders"] if order["id"] == order_id)
    assert guest_order["customer_phone"] == "+15551234567"

    lock_response = client.post("/api/orders/lock", headers=headers, json={"daily_menu_id": menu_id})
    assert lock_response.status_code == 200

    menu_response = client.get("/api/menu/today")
    assert menu_response.status_code == 200
    assert menu_response.json()["menu"][0]["status"] == "locked"

    prediction_response = client.post("/api/orders/predict", headers=headers, json={"daily_menu_id": menu_id})
    assert prediction_response.status_code == 200
    prediction = prediction_response.json()["predictions"][0]
    assert prediction["baseline_quantity"] == 0.5
    assert prediction["recommended_use_quantity"] <= prediction["available_quantity"]

    locked_order_response = client.post("/api/orders/public", json={
        "daily_menu_id": menu_id,
        "customer_name": "Late Customer",
        "customer_phone": "5551234568",
        "items": [{"dish_id": dish_id, "quantity": 1}],
        "policy_accepted": True,
    })
    assert locked_order_response.status_code == 409


def test_save_menu_updates_existing_service_menu_without_duplicate_records(client):
    db = SessionLocal()
    try:
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()

        existing_dish_1 = Dish(code="DISH_A", name="Dish A", description="first dish")
        existing_dish_2 = Dish(code="DISH_B", name="Dish B", description="second dish")
        existing_dish_3 = Dish(code="DISH_C", name="Dish C", description="third dish")
        tomato = Ingredient(code="TEST_TOMATO", name="Test Tomato", unit="kg", category="vegetable", current_stock=10, reorder_threshold=2)
        db.add_all([existing_dish_1, existing_dish_2, existing_dish_3, tomato])
        db.flush()
        db.add(RecipeSOP(dish_id=existing_dish_3.id, ingredient_id=tomato.id, quantity_per_base_unit=0.5, base_unit_count=1))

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


def test_ten_sop_twenty_guest_orders_production_yield_and_reconciliation(db, client, monkeypatch):
    import app.ml.training as training
    from app.api.orders import public_order_limiter

    monkeypatch.setattr(training, "load_champion", lambda: None)
    monkeypatch.setattr(public_order_limiter, "limit", 25)
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ingredients = [
        Ingredient(
            code=f"FLOW_ING_{index:02}",
            name=f"Flow Ingredient {index}",
            unit="kg",
            category="test",
            current_stock=100.0,
            reorder_threshold=1.0,
        )
        for index in range(10)
    ]
    dishes = [
        Dish(code=f"FLOW_DISH_{index:02}", name=f"Flow Dish {index}", description="Workflow test")
        for index in range(10)
    ]
    db.add_all([*ingredients, *dishes])
    db.flush()
    db.add_all([
        RecipeSOP(
            dish_id=dish.id,
            ingredient_id=ingredient.id,
            quantity_per_base_unit=0.1,
            base_unit_count=1,
            version_number=1,
        )
        for dish, ingredient in zip(dishes, ingredients)
    ])
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="draft")
    db.add(menu)
    db.flush()
    db.add_all([
        DailyMenuItem(
            daily_menu_id=menu.id,
            dish_id=dish.id,
            display_order=index + 1,
            unit_price=10,
        )
        for index, dish in enumerate(dishes)
    ])
    db.commit()
    menu_id = menu.id

    opened = client.post("/api/menu/open", headers=headers, json={"dish_ids": [dish.id for dish in dishes]})
    assert opened.status_code == 200
    client.cookies.clear()

    orders = []
    for index in range(20):
        dish = dishes[index % len(dishes)]
        response = client.post("/api/orders/public", json={
            "daily_menu_id": menu_id,
            "customer_name": f"Test Customer {index}",
            "customer_phone": f"+1 202 555 {1000 + index}",
            "items": [{"dish_id": dish.id, "quantity": 1 + index % 2}],
            "policy_accepted": True,
        })
        assert response.status_code == 200
        orders.append(response.json()["order_id"])
    assert len(set(orders)) == 20

    locked = client.post("/api/orders/lock", headers=headers, json={"daily_menu_id": menu_id})
    assert locked.status_code == 200
    first_prediction = client.post(
        "/api/orders/predict",
        headers=headers,
        json={"daily_menu_id": menu_id},
    ).json()
    assert len(first_prediction["predictions"]) == 10
    from app.models.production import StockConsumption

    db.expire_all()
    saved_predictions = db.query(StockConsumption).all()
    assert len(saved_predictions) == 10
    assert all(row.predicted_quantity is not None for row in saved_predictions)

    db.expire_all()
    stock_after_allocation = {
        ingredient.id: db.query(Ingredient).filter(Ingredient.id == ingredient.id).one().current_stock
        for ingredient in ingredients
    }
    allocation_rows = locked.json()["allocations"]["allocations"]
    for allocation in allocation_rows:
        ingredient = next(item for item in ingredients if item.id == allocation["ingredient_id"])
        assert stock_after_allocation[ingredient.id] == pytest.approx(100.0 - allocation["allocated"])

    batches = locked.json()["batches"]
    assert len(batches) == 10
    for batch in batches:
        for status in ("cooking", "yield_recorded"):
            response = client.post(
                f"/api/production/batches/{batch['batch_id']}/status",
                headers=headers,
                json={"status": status},
            )
            assert response.status_code == 200

    assert client.get("/api/chef-log/pending", headers=headers).json()["logs"]
    assert db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu_id).count() == 0

    extra_dish_index = next(
        index for index, dish in enumerate(dishes)
        if dish.id == batches[0]["dish_id"]
    )
    extra_ingredient = ingredients[extra_dish_index]
    for index, batch in enumerate(batches):
        planned = float(batch["planned_quantity"])
        extra_plates = 2 if index == 0 else 0
        consumptions = (
            db.query(StockConsumption)
            .filter(StockConsumption.production_batch_id == batch["batch_id"])
            .all()
        )
        structured_usage = [
            {
                "ingredient_id": item.ingredient_id,
                "quantity_used": float(item.quantity_allocated)
                + (0.2 if item.ingredient_id == extra_ingredient.id and extra_plates else 0.0),
                "quantity_returned": 0.0,
                "quantity_wasted": 0.0,
            }
            for item in consumptions
        ]
        response = client.post("/api/chef-log/submit", headers=headers, json={
            "production_batch_id": batch["batch_id"],
            "actual_yield": planned + extra_plates,
            "remarks": "extra today by 2 plates" if extra_plates else "Yield matched plan",
            "structured_usage": structured_usage,
        })
        assert response.status_code == 200
        if index == 0:
            db.expire_all()
            assert db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu_id).count() == 0

    assert client.get("/api/chef-log/pending", headers=headers).json()["logs"] == []
    db.expire_all()
    assert db.query(ServiceReconciliation).filter(ServiceReconciliation.daily_menu_id == menu_id).count() == 1
    assert all(
        db.query(Ingredient).filter(Ingredient.id == ingredient.id).one().current_stock
        == pytest.approx(stock_after_allocation[ingredient.id] - (0.2 if ingredient.id == extra_ingredient.id else 0.0))
        for ingredient in ingredients
    )

    next_menu = DailyMenu(
        service_date=date.today() + timedelta(days=1),
        meal_service="lunch",
        status="published",
    )
    db.add(next_menu)
    db.flush()
    db.add_all([
        DailyMenuItem(
            daily_menu_id=next_menu.id,
            dish_id=dish.id,
            display_order=index + 1,
            unit_price=10,
        )
        for index, dish in enumerate(dishes)
    ])
    db.commit()
    next_menu_id = next_menu.id
    next_order = client.post("/api/orders/public", json={
        "daily_menu_id": next_menu_id,
        "customer_name": "Next Service Customer",
        "customer_phone": "+1 202 555 2000",
        "items": [{"dish_id": dish.id, "quantity": 1} for dish in dishes],
        "policy_accepted": True,
    })
    assert next_order.status_code == 200
    next_lock = client.post(
        "/api/orders/lock",
        headers=headers,
        json={"daily_menu_id": next_menu_id},
    )
    assert next_lock.status_code == 200
    updated_prediction = client.post(
        "/api/orders/predict",
        headers=headers,
        json={"daily_menu_id": next_menu_id},
    ).json()
    predicted_row = next(
        row for row in updated_prediction["predictions"]
        if row["ingredient_id"] == extra_ingredient.id
    )
    assert predicted_row["source"] == "history_correction"
    assert predicted_row["predicted_quantity"] > predicted_row["baseline_quantity"]

    dashboard = client.get(
        f"/api/dashboard/summary?daily_menu_id={menu_id}",
        headers=headers,
    )
    assert dashboard.status_code == 200
    assert dashboard.json()["summary"]["total_orders"] == sum(
        item["quantity"]
        for order in client.get(f"/api/orders/service/{menu_id}", headers=headers).json()["orders"]
        for item in order["items"]
    )
    assert len(dashboard.json()["to_use"]) == 10
    dashboard_prediction = next(
        row for row in dashboard.json()["to_use"]
        if row["ingredient_id"] == extra_ingredient.id
    )
    assert dashboard_prediction["predicted_quantity"] > dashboard_prediction["theoretical_quantity"]

    reconciliation = client.get(f"/api/reconciliation/service/{menu_id}", headers=headers)
    assert reconciliation.status_code == 200
    assert reconciliation.json()["status"] == "reconciled"
    assert reconciliation.json()["total_raw_material_used"] > 0
    reconciliation_list = client.get("/api/reconciliation/service", headers=headers)
    assert reconciliation_list.status_code == 200
    assert any(
        row["daily_menu_id"] == menu_id and row["meal_service"] == "lunch"
        for row in reconciliation_list.json()["reconciliations"]
    )
