"""Regression tests for OTP naive vs aware datetime bug (GitHub issue #500)."""
import pytest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SASession

import bcrypt


@pytest.fixture
def db():
    import os; os.environ.setdefault("APP_ENV", "test"); os.environ.setdefault("DATABASE_URL", "sqlite:///./cloud_kitchen_otp_test.db"); os.environ.setdefault("SMS_PROVIDER", "mock")
    from app.db.base import Base
    from app.db.database import SessionLocal, engine
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        from app.models.user import OTPChallenge
        session.query(OTPChallenge).delete()
        session.commit()
        yield session
    finally:
        session.close()


def test_otp_naive_sent_at_resend_cooldown(db):
    """send_otp must NOT crash when challenge.sent_at is offset-naive (old DB row)."""
    from app.services.sms_service import SMSService
    from app.models.user import OTPChallenge

    mobile = "+19998887771"
    now_naive = datetime.utcnow()  # offset-naive, as stored by old migration

    challenge = OTPChallenge(
        mobile_number=mobile,
        otp_hash="x",
        expires_at=now_naive + timedelta(minutes=10),
    )
    # Simulate a challenge that was sent just 10 seconds ago (should trigger cooldown)
    challenge.sent_at = now_naive - timedelta(seconds=10)
    challenge.attempts = 0
    db.add(challenge)
    db.commit()

    result = SMSService.send_otp(db, mobile)
    # Must not raise TypeError; must return cooldown status
    assert result["status"] == "cooldown"


def test_otp_naive_sent_at_past_cooldown(db):
    """send_otp must succeed when naive sent_at is past the cooldown window."""
    from app.services.sms_service import SMSService
    from app.models.user import OTPChallenge

    mobile = "+19998887772"
    now_naive = datetime.utcnow()

    challenge = OTPChallenge(
        mobile_number=mobile,
        otp_hash="x",
        expires_at=now_naive - timedelta(minutes=5),  # expired
    )
    # Sent 5 minutes ago — cooldown window (60s) has passed
    challenge.sent_at = now_naive - timedelta(minutes=5)
    challenge.attempts = 0
    db.add(challenge)
    db.commit()

    result = SMSService.send_otp(db, mobile)
    # Must not crash; expect a new OTP to be generated
    assert result["status"] in {"sent", "config_required"}


def test_otp_naive_expires_at_verify(db):
    """verify_otp must handle naive expires_at without crashing."""
    from app.services.sms_service import SMSService
    from app.models.user import OTPChallenge

    mobile = "+15554443331"
    otp_code = "123456"
    now_naive = datetime.utcnow()

    challenge = OTPChallenge(
        mobile_number=mobile,
        otp_hash=bcrypt.hashpw(otp_code.encode(), bcrypt.gensalt()).decode(),
    )
    challenge.expires_at = now_naive + timedelta(minutes=10)  # naive
    challenge.sent_at = now_naive
    challenge.attempts = 0

    db.add(challenge)
    db.commit()

    result = SMSService.verify_otp(db, mobile, otp_code)
    assert result is True


def test_otp_naive_consumed_at_recent_verified(db):
    """has_recent_verified_challenge must handle naive consumed_at without crashing."""
    from app.services.sms_service import SMSService
    from app.models.user import OTPChallenge

    mobile = "+14443332221"
    now_naive = datetime.utcnow()

    challenge = OTPChallenge(
        mobile_number=mobile,
        otp_hash="x",
    )
    challenge.expires_at = now_naive + timedelta(minutes=10)
    challenge.sent_at = now_naive - timedelta(minutes=5)
    challenge.consumed_at = now_naive - timedelta(minutes=1)  # naive
    challenge.attempts = 1

    db.add(challenge)
    db.commit()

    result = SMSService.has_recent_verified_challenge(db, mobile)
    assert result is True


def test_dev_otp_visible_in_test_mode(db):
    """dev_otp must be returned in test mode with mock provider."""
    from app.services.sms_service import SMSService

    mobile = "+13332221111"
    result = SMSService.send_otp(db, mobile)
    assert result["status"] == "sent"
    assert "dev_otp" in result
    assert len(result["dev_otp"]) == 6
    assert result["dev_otp"].isdigit()


def test_dev_otp_not_visible_in_production(db):
    """dev_otp must NOT be returned when APP_ENV=production."""
    from app.services.sms_service import SMSService
    from app.core import config as config_module

    # Directly patch the module-level constants used by SMSService
    original_env = config_module.APP_ENV
    original_provider = config_module.SMS_PROVIDER

    try:
        config_module.APP_ENV = "production"
        config_module.SMS_PROVIDER = "twilio"

        mobile = "+12221110000"
        result = SMSService.send_otp(db, mobile)
        # In production with no Twilio credentials, it returns config_required
        # but regardless, dev_otp must never be present
        assert "dev_otp" not in result
    finally:
        config_module.APP_ENV = original_env
        config_module.SMS_PROVIDER = original_provider
