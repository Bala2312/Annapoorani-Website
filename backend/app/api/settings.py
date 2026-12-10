from fastapi import APIRouter, Depends

from app.core.config import (
    ALLOW_STAFF_REGISTRATION,
    APP_ENV,
    APP_NAME,
    BUSINESS_CURRENCY,
    BUSINESS_EMAIL,
    BUSINESS_PHONE,
    BUSINESS_TIMEZONE,
    EXPENSE_CATEGORIES,
    MARKET_PRICE_SOURCE,
    MONITORING_DSN,
    OPERATIONAL_POLICIES,
    ORDER_CONFIRMATION_MODE,
    PAYMENT_MODE,
    PUBLIC_ORDERING_ENABLED,
    SERVICE_DAY_CUTOFF,
    SMS_CONFIGURED,
    SMS_PROVIDER,
)
from app.core.permissions import ROLE_PERMISSIONS
from app.core.security import require_permission

router = APIRouter()


@router.get("/public")
def public_settings():
    return {
        "public_ordering_enabled": PUBLIC_ORDERING_ENABLED,
        "business_name": APP_NAME,
        "business_phone": BUSINESS_PHONE or None,
        "business_email": BUSINESS_EMAIL or None,
        "order_confirmation_mode": ORDER_CONFIRMATION_MODE,
        "payment_mode": PAYMENT_MODE,
        "currency": BUSINESS_CURRENCY or None,
    }


@router.get("/operational")
def operational_settings(_: object = Depends(require_permission("settings"))):
    return {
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
            "enabled": PUBLIC_ORDERING_ENABLED,
            "confirmation_mode": ORDER_CONFIRMATION_MODE,
            "payment_mode": PAYMENT_MODE,
            "currency": BUSINESS_CURRENCY or None,
        },
        "integrations": {
            "sms": {"provider": SMS_PROVIDER or None, "configured": SMS_CONFIGURED},
            "market_prices": {"source": MARKET_PRICE_SOURCE or None, "configured": bool(MARKET_PRICE_SOURCE)},
            "monitoring": {"configured": bool(MONITORING_DSN), "active": False},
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
    }
