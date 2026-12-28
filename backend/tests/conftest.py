import os

os.environ["APP_ENV"] = "test"
os.environ["DEPLOYMENT_ENV"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///./cloud_kitchen_test.db")
os.environ["SMS_PROVIDER"] = "mock"
os.environ.setdefault("ALLOW_TEST_DATABASE_RESET", "true")

import pytest
from sqlalchemy.orm import Session

@pytest.fixture(autouse=True)
def clear_rate_limiters():
    from app.api.auth import (
        login_identifier_limiter,
        login_ip_limiter,
        mfa_verify_identity_limiter,
        mfa_verify_ip_limiter,
        otp_ip_limiter,
        password_reset_identity_limiter,
        password_reset_ip_limiter,
        otp_phone_limiter,
        otp_verify_ip_limiter,
        otp_verify_phone_limiter,
    )
    from app.api.orders import public_order_limiter
    from app.api.customer import contact_change_limiter

    limiters = (
        login_identifier_limiter,
        login_ip_limiter,
        otp_ip_limiter,
        otp_phone_limiter,
        otp_verify_ip_limiter,
        otp_verify_phone_limiter,
        mfa_verify_identity_limiter,
        mfa_verify_ip_limiter,
        password_reset_identity_limiter,
        password_reset_ip_limiter,
        public_order_limiter,
        contact_change_limiter,
    )
    for limiter in limiters:
        limiter.clear()
    yield
    for limiter in limiters:
        limiter.clear()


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
        from app.models.production import ProductionBatch, StockConsumption
        from app.models.reconciliation import ServiceReconciliation
        from app.models.order import OrderItem, Order
        from app.models.order_notification import OrderNotificationOutbox
        from app.models.menu import DailyMenuItem, DailyMenu
        from app.models.dish import Dish, DishComponent
        from app.models.recipe import RecipeSOP
        from app.models.ingredient import Ingredient
        from app.models.inventory import InventoryMovement
        from app.models.inventory import MandiPriceRecord, MandiPriceSyncRun
        from app.models.notification import Notification
        from app.models.audit import AuditLog
        from app.models.daily_summary import DailySummary
        from app.models.ai_learning import (
            ForecastResult,
            IngredientLearningSignal,
            LearningObservation,
            ModelUpdateLog,
        )
        from app.models.user import AdminMFAChallenge, PasswordResetToken, User
        from app.models.contact import ContactEnquiry
        from app.models.user import EmailOTPChallenge
        from app.models.business_config import BusinessSetting
        from app.models.policy import PolicyDocument
        from app.models.role import Role
        from app.models.customer_profile import CustomerAddress, CustomerProfile
        from app.models.support import SupportTicket, TicketAttachment, TicketMessage
        db.query(CustomerAddress).delete()
        db.query(CustomerProfile).delete()

        db.query(WasteDecomposition).delete()
        db.query(YieldEntry).delete()
        db.query(ServiceReconciliation).delete()
        db.query(StockConsumption).delete()
        db.query(ProductionBatch).delete()
        from app.models.whatsapp import WhatsAppSession
        db.query(WhatsAppSession).delete()
        db.query(OrderItem).delete()
        db.query(OrderNotificationOutbox).delete()
        db.query(Order).delete()
        db.query(DailyMenuItem).delete()
        db.query(DailyMenu).delete()
        db.query(InventoryMovement).delete()
        db.query(MandiPriceRecord).delete()
        db.query(MandiPriceSyncRun).delete()
        db.query(Notification).delete()
        db.query(TicketAttachment).delete()
        db.query(TicketMessage).delete()
        db.query(SupportTicket).delete()
        db.query(ContactEnquiry).delete()
        db.query(EmailOTPChallenge).delete()
        db.query(PasswordResetToken).delete()
        db.query(AdminMFAChallenge).delete()
        db.query(PolicyDocument).delete()
        db.query(BusinessSetting).delete()
        db.query(AuditLog).delete()
        db.query(DailySummary).delete()
        db.query(IngredientLearningSignal).delete()
        db.query(ModelUpdateLog).delete()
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
