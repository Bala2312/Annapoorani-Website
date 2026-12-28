from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Literal
import json
from datetime import datetime, timezone

from app.core.config import (
    ALLOW_STAFF_REGISTRATION,
    APP_ENV,
    APP_NAME,
    BUSINESS_ADDRESS,
    BUSINESS_CURRENCY,
    BUSINESS_EMAIL,
    BUSINESS_FSSAI,
    BUSINESS_PHONE,
    BUSINESS_TIMEZONE,
    EXPENSE_CATEGORIES,
    MARKET_PRICE_SOURCE,
    MONITORING_DSN,
    MONITORING_WEBHOOK_URL,
    OPERATIONAL_POLICIES,
    ORDER_CONFIRMATION_MODE,
    PAYMENT_MODE,
    PUBLIC_ORDERING_ENABLED,
    public_ordering_is_enabled,
    razorpay_configured,
    whatsapp_configured,
    SERVICE_DAY_CUTOFF,
    SMS_CONFIGURED,
    SMS_PROVIDER,
    SMTP_CONFIGURED,
    ADMIN_VERIFICATION_EMAIL,
    ADMIN_VERIFICATION_PHONE,
)
from app.core.permissions import ROLE_PERMISSIONS
from app.core.security import require_permission
from app.db.session import get_db
from app.models.business_config import BusinessSetting
from app.core.security import get_current_user
from app.models.user import User

router = APIRouter()


class SettingsUpdate(BaseModel):
    timezone: str = Field(default="Asia/Kolkata", max_length=80)
    cutoff: str = Field(default="00:00", pattern=r"(?:[01]\d|2[0-3]):[0-5]\d")
    business_phone: str = Field(default="", max_length=30)
    business_email: str = Field(default="", max_length=255)
    kitchen_address: str = Field(default="", max_length=300)
    # UPI pay link sent to WhatsApp customers (the kitchen confirms each payment).
    upi_id: str = Field(default="", max_length=100, pattern=r"^$|^[A-Za-z0-9._-]{2,256}@[A-Za-z0-9.-]{2,64}$")
    upi_payee_name: str = Field(default="", max_length=100)
    # Shown as "Send HI to order on WhatsApp" once the bot is connected.
    whatsapp_order_number: str = Field(default="", max_length=20, pattern=r"^$|^\+?[0-9 ]{10,16}$")
    gst_rate: float = Field(default=18, ge=0, le=100)
    delivery_fee: float = Field(default=0, ge=0)
    extra_fees: dict = Field(default_factory=dict)
    payment_mode: Literal["unconfigured", "manual", "online"] = "manual"
    order_confirmation_mode: Literal["unconfigured", "manual", "automatic"] = "manual"
    public_ordering_enabled: bool = False
    expense_categories: list[str] = Field(default_factory=list)
    role_permissions: dict = Field(default_factory=dict)
    domain: str = Field(default="", max_length=255)
    hosting_region: str = Field(default="", max_length=100)


@router.get("/public")
def public_settings(db: Session = Depends(get_db)):
    persisted = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
    saved = json.loads(persisted.value) if persisted else {}
    return {
        "public_ordering_enabled": public_ordering_is_enabled(saved),
        "business_name": APP_NAME,
        "business_phone": saved.get("business_phone") or BUSINESS_PHONE or None,
        "business_email": saved.get("business_email") or BUSINESS_EMAIL or None,
        "kitchen_address": saved.get("kitchen_address") or BUSINESS_ADDRESS or None,
        "whatsapp_order_number": (
            "".join(ch for ch in (saved.get("whatsapp_order_number") or "918248865750") if ch.isdigit()) or None
        ) if whatsapp_configured() else None,
        "fssai_number": BUSINESS_FSSAI,
        "order_confirmation_mode": saved.get("order_confirmation_mode") or ORDER_CONFIRMATION_MODE,
        "payment_mode": saved.get("payment_mode") or PAYMENT_MODE,
        "online_payment": (saved.get("payment_mode") or PAYMENT_MODE) == "online" and razorpay_configured(),
        "currency": BUSINESS_CURRENCY or None,
        "gst_rate": float(saved.get("gst_rate", 18)),
        "delivery_fee": float(saved.get("delivery_fee", 0)),
        "extra_fees": saved.get("extra_fees", {}),
    }


@router.put("/operational")
def update_operational_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("settings")),
):
    key = "operational"
    row = db.query(BusinessSetting).filter(BusinessSetting.key == key).first()
    existing = json.loads(row.value) if row else {}
    value = {**existing, **payload.model_dump(exclude_unset=True)}
    if payload.public_ordering_enabled and not PUBLIC_ORDERING_ENABLED:
        raise HTTPException(
            status_code=409,
            detail="Set PUBLIC_ORDERING_ENABLED=true in deployment configuration before enabling online orders.",
        )
    if payload.public_ordering_enabled and not public_ordering_is_enabled(value):
        raise HTTPException(
            status_code=409,
            detail="Production ordering needs manual order confirmation, and payment set to Manual or to Online with Razorpay keys configured.",
        )
    if row is None:
        row = BusinessSetting(key=key, value=json.dumps(value, sort_keys=True))
        db.add(row)
    else:
        row.value = json.dumps(value, sort_keys=True)
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {"status": "saved", "settings": value}


@router.get("/operational")
def operational_settings(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("settings")),
):
    persisted = db.query(BusinessSetting).filter(BusinessSetting.key == "operational").first()
    saved = json.loads(persisted.value) if persisted else {}
    result = {
        "environment": APP_ENV,
        "service_day": {
            "timezone": BUSINESS_TIMEZONE,
            "cutoff": SERVICE_DAY_CUTOFF,
        },
        "business_contact": {
            "phone": BUSINESS_PHONE or None,
            "email": BUSINESS_EMAIL or None,
            "configured": bool(BUSINESS_PHONE or BUSINESS_EMAIL),
        },
        "ordering": {
            "enabled": public_ordering_is_enabled(saved),
            "confirmation_mode": saved.get("order_confirmation_mode", ORDER_CONFIRMATION_MODE),
            "payment_mode": saved.get("payment_mode", PAYMENT_MODE),
            "currency": BUSINESS_CURRENCY or None,
        },
        "integrations": {
            "sms": {"provider": SMS_PROVIDER or None, "configured": SMS_CONFIGURED},
            "email": {"provider": "smtp", "configured": SMTP_CONFIGURED},
            "market_prices": {"source": MARKET_PRICE_SOURCE or None, "configured": bool(MARKET_PRICE_SOURCE)},
            "monitoring": {
                "configured": bool(MONITORING_DSN or MONITORING_WEBHOOK_URL),
                "active": bool(MONITORING_WEBHOOK_URL),
            },
        },
        "admin_verification": {
            "email": ADMIN_VERIFICATION_EMAIL,
            "phone": ADMIN_VERIFICATION_PHONE,
            "both_channels_required": SMS_CONFIGURED,
        },
        "expense_categories": EXPENSE_CATEGORIES,
        "staff_registration_enabled": ALLOW_STAFF_REGISTRATION,
        "role_permissions": {
            role.value: sorted(permissions)
            for role, permissions in ROLE_PERMISSIONS.items()
        },
        "policies": {
            key: value
            for key, value in OPERATIONAL_POLICIES.items()
            if key in {"privacy", "cancellation", "refund", "allergy"} and isinstance(value, str)
        },
        "pending_policy_keys": [
            key
            for key in ("privacy", "cancellation", "refund", "allergy")
            if not isinstance(OPERATIONAL_POLICIES.get(key), str) or not OPERATIONAL_POLICIES[key].strip()
        ],
        "pending_owner_inputs": [
            "hosting and domain",
            "dish prices, taxes, and delivery fees",
            "payment gateway and collection process",
            "business phone and enquiry email",
            "Twilio SMS credentials",
            "market-price provider and credentials",
            "privacy, cancellation, refund, and allergy policies",
            "final timezone and service-day cutoff",
        ],
        "saved": {**saved, "public_ordering_enabled": public_ordering_is_enabled(saved)},
    }
    if saved:
        result["service_day"]["timezone"] = saved.get("timezone", result["service_day"]["timezone"])
        result["service_day"]["cutoff"] = saved.get("cutoff", result["service_day"]["cutoff"])
        result["business_contact"]["phone"] = saved.get("business_phone") or result["business_contact"]["phone"]
        result["business_contact"]["email"] = saved.get("business_email") or result["business_contact"]["email"]
        result["ordering"]["enabled"] = public_ordering_is_enabled(saved)
        result["ordering"]["confirmation_mode"] = saved.get("order_confirmation_mode", result["ordering"]["confirmation_mode"])
        result["ordering"]["payment_mode"] = saved.get("payment_mode", result["ordering"]["payment_mode"])
        result["expense_categories"] = saved.get("expense_categories", result["expense_categories"])
        if saved.get("role_permissions"):
            result["role_permissions"] = saved["role_permissions"]
    return result
