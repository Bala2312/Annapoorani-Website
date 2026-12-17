import base64
import secrets
from datetime import datetime, timedelta, timezone
from urllib import request as urllib_request
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.core import config as config_module
from app.core.passwords import hash_secret, verify_secret
from app.models.user import OTPChallenge
from app.core.config import CLOUDFLARE_WORKERS

OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60


def normalize_mobile_number(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    return f"+{digits}" if digits and value.startswith("+") else digits


class SMSService:
    @staticmethod
    async def send_message_async(mobile_number: str, body: str, worker_env=None) -> None:
        if not CLOUDFLARE_WORKERS:
            SMSService.send_message(mobile_number, body)
            return
        mobile = normalize_mobile_number(mobile_number)
        if len(mobile.lstrip("+")) < 8:
            raise ValueError("A valid mobile number is required.")
        if config_module.SMS_PROVIDER != "twilio" or not (
            config_module.TWILIO_ACCOUNT_SID
            and config_module.TWILIO_AUTH_TOKEN
            and config_module.TWILIO_PHONE_NUMBER
        ):
            raise RuntimeError("Transactional SMS delivery is not configured.")
        from js import Object, fetch
        from pyodide.ffi import to_js

        payload = urlencode({
            "From": config_module.TWILIO_PHONE_NUMBER,
            "To": mobile,
            "Body": body[:1500],
        })
        auth = base64.b64encode(
            f"{config_module.TWILIO_ACCOUNT_SID}:{config_module.TWILIO_AUTH_TOKEN}".encode()
        ).decode()
        url = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{config_module.TWILIO_ACCOUNT_SID}/Messages.json"
        )
        options = to_js(
            {
                "method": "POST",
                "headers": {
                    "Authorization": f"Basic {auth}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                "body": payload,
            },
            dict_converter=Object.fromEntries,
        )
        response = await fetch(url, options)
        if not response.ok:
            raise RuntimeError("Unable to deliver transactional SMS.")

    @staticmethod
    def send_message(mobile_number: str, body: str) -> None:
        mobile = normalize_mobile_number(mobile_number)
        if len(mobile.lstrip("+")) < 8:
            raise ValueError("A valid mobile number is required.")
        if config_module.SMS_PROVIDER != "twilio" or not (
            config_module.TWILIO_ACCOUNT_SID
            and config_module.TWILIO_AUTH_TOKEN
            and config_module.TWILIO_PHONE_NUMBER
        ):
            raise RuntimeError("Transactional SMS delivery is not configured.")
        payload = urlencode({
            "From": config_module.TWILIO_PHONE_NUMBER,
            "To": mobile,
            "Body": body[:1500],
        }).encode()
        auth = base64.b64encode(
            f"{config_module.TWILIO_ACCOUNT_SID}:{config_module.TWILIO_AUTH_TOKEN}".encode()
        ).decode()
        req = urllib_request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{config_module.TWILIO_ACCOUNT_SID}/Messages.json",
            data=payload,
            method="POST",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib_request.urlopen(req, timeout=10):
                pass
        except Exception as exc:
            raise RuntimeError("Unable to deliver transactional SMS.") from exc

    @staticmethod
    def generate_otp() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    @staticmethod
    def send_otp(db: Session, mobile_number: str) -> dict:
        mobile = normalize_mobile_number(mobile_number)
        if len(mobile.lstrip("+")) < 8:
            return {"status": "invalid", "message": "A valid mobile number is required."}
        now = datetime.now(timezone.utc)
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == mobile).first()
        if challenge and challenge.sent_at:
            sent_at = challenge.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            if (now - sent_at).total_seconds() < OTP_RESEND_COOLDOWN_SECONDS:
                return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = SMSService.generate_otp()
        if challenge is None:
            challenge = OTPChallenge(mobile_number=mobile, otp_hash="", expires_at=now)
            db.add(challenge)
        challenge.otp_hash = hash_secret(code, db)
        challenge.expires_at = now + timedelta(minutes=OTP_TTL_MINUTES)
        challenge.sent_at = now
        challenge.attempts = 0
        challenge.consumed_at = None
        db.flush()
        if config_module.SMS_PROVIDER == "twilio":
            if not (config_module.TWILIO_ACCOUNT_SID and config_module.TWILIO_AUTH_TOKEN and config_module.TWILIO_PHONE_NUMBER):
                return {"status": "config_required", "message": "SMS provider credentials are not configured."}
            payload = urlencode({"From": config_module.TWILIO_PHONE_NUMBER, "To": mobile, "Body": f"Your Annapoorani OTP is {code}. Valid for 10 minutes."}).encode()
            auth = base64.b64encode(f"{config_module.TWILIO_ACCOUNT_SID}:{config_module.TWILIO_AUTH_TOKEN}".encode()).decode()
            req = urllib_request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{config_module.TWILIO_ACCOUNT_SID}/Messages.json", data=payload, method="POST", headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"})
            try:
                with urllib_request.urlopen(req, timeout=10):
                    pass
            except Exception:
                return {"status": "delivery_failed", "message": "Unable to deliver OTP. Please try again."}
            db.commit()
            return {"status": "sent", "provider": "twilio", "message": "OTP sent."}
        if config_module.APP_ENV in {"development", "test"} and config_module.SMS_PROVIDER in {"", "mock", "development"}:
            db.commit()
            result = {"status": "sent", "provider": "development", "message": "Development OTP created. Configure SMS_PROVIDER=twilio for delivery."}
            # Expose dev_otp for local testing only - never in production
            if config_module.APP_ENV in {"development", "test"}:
                result["dev_otp"] = code
            return result
        return {"status": "config_required", "message": "SMS OTP provider is not configured."}

    @staticmethod
    async def send_otp_async(db: Session, mobile_number: str) -> dict:
        mobile = normalize_mobile_number(mobile_number)
        if len(mobile.lstrip("+")) < 8:
            return {"status": "invalid", "message": "A valid mobile number is required."}
        now = datetime.now(timezone.utc)
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == mobile).first()
        if challenge and challenge.sent_at:
            sent_at = challenge.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            if (now - sent_at).total_seconds() < OTP_RESEND_COOLDOWN_SECONDS:
                return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = SMSService.generate_otp()
        if challenge is None:
            challenge = OTPChallenge(mobile_number=mobile, otp_hash="", expires_at=now)
            db.add(challenge)
        challenge.otp_hash = hash_secret(code, db)
        challenge.expires_at = now + timedelta(minutes=OTP_TTL_MINUTES)
        challenge.sent_at = now
        challenge.attempts = 0
        challenge.consumed_at = None
        db.flush()
        if config_module.SMS_PROVIDER == "twilio":
            await SMSService.send_message_async(
                mobile,
                f"Your Annapoorani OTP is {code}. Valid for 10 minutes.",
            )
            db.commit()
            return {"status": "sent", "provider": "twilio", "message": "OTP sent."}
        return {"status": "config_required", "message": "SMS OTP provider is not configured."}

    @staticmethod
    async def send_otp_for_request(db: Session, mobile_number: str) -> dict:
        if CLOUDFLARE_WORKERS:
            try:
                return await SMSService.send_otp_async(db, mobile_number)
            except Exception:
                db.rollback()
                return {"status": "delivery_failed", "message": "Unable to deliver OTP. Please try again."}
        return SMSService.send_otp(db, mobile_number)

    @staticmethod
    def verify_otp(db: Session, mobile_number: str, otp: str) -> bool:
        mobile = normalize_mobile_number(mobile_number)
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == mobile).first()
        now = datetime.now(timezone.utc)
        if not challenge:
            return False
        # Ensure consumed_at and expires_at are timezone-aware for comparison
        consumed_at = challenge.consumed_at
        if consumed_at is not None and consumed_at.tzinfo is None:
            consumed_at = consumed_at.replace(tzinfo=timezone.utc)
        expires_at = challenge.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if consumed_at or (expires_at and expires_at < now) or challenge.attempts >= OTP_MAX_ATTEMPTS:
            return False
        challenge.attempts += 1
        if not verify_secret(otp.strip(), challenge.otp_hash, db):
            db.commit()
            return False
        challenge.consumed_at = now
        db.commit()
        return True

    @staticmethod
    def has_recent_verified_challenge(db: Session, mobile_number: str) -> bool:
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == normalize_mobile_number(mobile_number)).first()
        if not challenge or not challenge.consumed_at:
            return False
        # Ensure consumed_at is timezone-aware for comparison
        consumed_at = challenge.consumed_at
        if consumed_at.tzinfo is None:
            consumed_at = consumed_at.replace(tzinfo=timezone.utc)
        return consumed_at >= datetime.now(timezone.utc) - timedelta(minutes=OTP_TTL_MINUTES)
