import os

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///./cloud_kitchen_test.db"
os.environ["SMS_PROVIDER"] = "mock"

import pytest
from sqlalchemy.orm import Session

@pytest.fixture
def db():
    """Database session fixture for tests."""
    from app.db.base import Base
    from app.db.database import SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # Clean up in correct order to respect foreign keys
        from app.models.yield_log import WasteDecomposition, YieldEntry
        from app.models.production import ProductionBatch
        from app.models.reconciliation import ServiceReconciliation
        from app.models.order import OrderItem, Order
        from app.models.menu import DailyMenuItem, DailyMenu
        from app.models.dish import Dish, DishComponent
        from app.models.recipe import RecipeSOP
        from app.models.ingredient import Ingredient
        from app.models.inventory import InventoryMovement
        from app.models.notification import Notification
        from app.models.audit import AuditLog
        from app.models.daily_summary import DailySummary
        from app.models.ai_learning import LearningObservation, ForecastResult
        from app.models.user import User
        from app.models.role import Role

        db.query(WasteDecomposition).delete()
        db.query(YieldEntry).delete()
        db.query(ServiceReconciliation).delete()
        db.query(ProductionBatch).delete()
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(InventoryMovement).delete()
        db.query(Notification).delete()
        db.query(AuditLog).delete()
        db.query(DailySummary).delete()
        db.query(ForecastResult).delete()
        db.query(LearningObservation).delete()
        db.query(RecipeSOP).delete()
        db.query(DishComponent).delete()
        db.query(Dish).delete()
        db.query(Ingredient).delete()
        db.query(User).delete()
        db.query(Role).delete()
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
