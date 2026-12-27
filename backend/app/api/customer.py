import json
import base64
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_SECURE,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.customer_profile import CustomerAddress, CustomerProfile
from app.models.dish import Dish
from app.models.audit import AuditLog
from app.models.order import Order
from app.models.order_notification import OrderNotificationOutbox
from app.models.recipe import RecipeSOP
from app.models.user import AdminMFAChallenge, EmailOTPChallenge, OTPChallenge, PasswordResetToken, User
from app.models.support import SupportTicket
from app.models.notification import Notification
from app.core.permissions import Role
from app.core.business_time import iso_utc
from app.core.config import AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS
from app.core.rate_limit import RateLimitBackendUnavailable, create_rate_limiter
from app.services.email_service import EmailService
from app.services.sms_service import SMSService


router = APIRouter()
contact_change_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "customer-contact-change")


class ProfileUpdate(BaseModel):
    full_name: str = Field(default="", max_length=150)
    age: int | None = Field(default=None, ge=1, le=120)
    sex: str = Field(default="", max_length=30)
    favorite_dishes: list[str] = Field(default_factory=list)
    dietary_preferences: str = Field(default="", max_length=500)
    allergy_notes: str = Field(default="", max_length=1000)
    communication_preferences: str = Field(default="", max_length=500)
    order_email_notifications: bool | None = None
    order_sms_notifications: bool | None = None


class AddressInput(BaseModel):
    id: int | None = None
    label: str = Field(default="Home", max_length=50)
    house_flat: str = Field(..., min_length=1, max_length=150)
    street: str = Field(..., min_length=1, max_length=255)
    area: str = Field(..., min_length=1, max_length=150)
    city: str = Field(..., min_length=1, max_length=100)
    pin_code: str = Field(..., min_length=4, max_length=20)
    landmark: str = Field(default="", max_length=255)
    delivery_instructions: str = Field(default="", max_length=1000)
    is_default: bool = False


class EmailChangeRequest(BaseModel):
    email: EmailStr


class EmailChangeConfirm(EmailChangeRequest):
    otp: str = Field(..., min_length=4, max_length=12)


class PhoneChangeRequest(BaseModel):
    phone: str = Field(..., min_length=8, max_length=30)


class PhoneChangeConfirm(PhoneChangeRequest):
    otp: str = Field(..., min_length=4, max_length=12)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6, max_length=128)


class AccountDeletion(BaseModel):
    current_password: str
    confirmation: str


def _profile(db: Session, user: User) -> CustomerProfile:
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == user.id).first()
    if profile is None:
        profile = CustomerProfile(user_id=user.id)
        db.add(profile)
        db.flush()
    return profile


def _require_customer(user: User) -> None:
    if not user.role or user.role.name != Role.CUSTOMER.value:
        raise HTTPException(status_code=403, detail="This workflow is available to customer accounts only.")


def _check_new_password(password: str) -> None:
    from app.api.auth import validate_customer_password

    validate_customer_password(password)


def _normalize_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    return f"+{digits}" if value.strip().startswith("+") else digits


def _enforce_contact_change_rate_limit(request: Request, identity: str) -> None:
    client_ip = request.client.host if request.client else "unknown"
    try:
        retry_after = [
            remaining
            for key in (client_ip, identity)
            if (remaining := contact_change_limiter.check(key)) is not None
        ]
    except RateLimitBackendUnavailable as exc:
        raise HTTPException(status_code=503, detail="Contact verification is temporarily unavailable.") from exc
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many verification requests. Please wait before trying again.",
            headers={"Retry-After": str(max(retry_after))},
        )


@router.get("/profile")
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    profile = _profile(db, current_user)
    db.commit()
    addresses = db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).order_by(
        CustomerAddress.is_default.desc(), CustomerAddress.id.asc()
    ).all()
    favorites = json.loads(profile.favorite_dishes) if profile.favorite_dishes else []
    return {
        "profile": {
            "name": current_user.full_name,
            "username": current_user.username,
            "email": current_user.email,
            "phone": current_user.mobile_number,
            "age": profile.age,
            "sex": profile.sex,
            "favorite_dishes": favorites if isinstance(favorites, list) else [],
            "dietary_preferences": profile.dietary_preferences,
            "allergy_notes": profile.allergy_notes,
            "communication_preferences": profile.communication_preferences,
            "order_email_notifications": profile.order_email_notifications,
            "order_sms_notifications": profile.order_sms_notifications,
        },
        "addresses": [
            {
                "id": address.id,
                "label": address.label,
                "house_flat": address.house_flat,
                "street": address.street,
                "area": address.area,
                "city": address.city,
                "pin_code": address.pin_code,
                "landmark": address.landmark,
                "delivery_instructions": address.delivery_instructions,
                "is_default": address.is_default,
            }
            for address in addresses
        ],
    }


@router.put("/profile")
def update_profile(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    profile = _profile(db, current_user)
    if payload.full_name.strip():
        current_user.full_name = payload.full_name.strip()
    profile.age = payload.age
    profile.sex = payload.sex.strip()
    profile.favorite_dishes = json.dumps(sorted(set(payload.favorite_dishes)), ensure_ascii=False)
    profile.dietary_preferences = payload.dietary_preferences.strip()
    profile.allergy_notes = payload.allergy_notes.strip()
    profile.communication_preferences = payload.communication_preferences.strip()
    if payload.order_email_notifications is not None:
        profile.order_email_notifications = payload.order_email_notifications
    if payload.order_sms_notifications is not None:
        profile.order_sms_notifications = payload.order_sms_notifications
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_profile(db=db, current_user=current_user)


@router.put("/addresses")
def save_address(
    payload: AddressInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    profile = _profile(db, current_user)
    if payload.is_default:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).update({"is_default": False})

    address = None
    if payload.id:
        address = db.query(CustomerAddress).filter(
            CustomerAddress.id == payload.id,
            CustomerAddress.user_id == current_user.id,
        ).first()
        if address is None:
            raise HTTPException(status_code=404, detail="Saved address not found.")
    else:
        address = CustomerAddress(user_id=current_user.id, profile_id=profile.id)
        db.add(address)

    address.label = payload.label.strip() or "Home"
    address.house_flat = payload.house_flat.strip()
    address.street = payload.street.strip()
    address.area = payload.area.strip()
    address.city = payload.city.strip()
    address.pin_code = payload.pin_code.strip()
    address.landmark = payload.landmark.strip()
    address.delivery_instructions = payload.delivery_instructions.strip()
    address.is_default = payload.is_default
    db.flush()

    if not db.query(CustomerAddress).filter(
        CustomerAddress.user_id == current_user.id,
        CustomerAddress.is_default.is_(True),
    ).first():
        address.is_default = True

    db.commit()
    return get_profile(db=db, current_user=current_user)


@router.delete("/addresses/{address_id}")
def delete_address(
    address_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    address = db.query(CustomerAddress).filter(
        CustomerAddress.id == address_id,
        CustomerAddress.user_id == current_user.id,
    ).first()
    if address is None:
        raise HTTPException(status_code=404, detail="Saved address not found.")
    was_default = address.is_default
    db.delete(address)
    db.flush()
    if was_default:
        replacement = db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).order_by(CustomerAddress.id.asc()).first()
        if replacement:
            replacement.is_default = True
    db.commit()
    return get_profile(db=db, current_user=current_user)


# Different names for the same food, so a warning does not depend on the word used.
_ALLERGY_SYNONYMS = (
    {"peanut", "groundnut"},
    {"milk", "dairy", "lactose", "curd", "ghee", "butter", "paneer", "cheese", "cream", "yogurt", "yoghurt"},
    {"wheat", "gluten", "maida", "atta", "rava", "semolina"},
    {"nut", "peanut", "groundnut", "cashew", "almond", "pista", "walnut"},
    {"sesame", "gingelly", "til"},
    {"soy", "soya"},
    {"coconut"},
)
_ALLERGY_FILLER = {
    "a", "am", "all", "allergic", "allergy", "allergies", "and", "any", "are", "avoid", "from", "i", "im", "intolerant",
    "is", "me", "my", "no", "none", "nil", "na", "not", "of", "or", "please", "product", "products", "severe",
    "the", "to", "very", "with", "without",
}


def _allergy_terms(notes: str) -> dict[str, set[str]]:
    """Turn "peanuts and milk" into {"peanut": {...}, "milk": {...}} with other names for each."""
    terms: dict[str, set[str]] = {}
    for raw in re.findall(r"[^\W\d_]+", notes.lower()):
        if raw in _ALLERGY_FILLER or len(raw) < 3:
            continue
        word = raw[:-1] if raw.endswith("s") and not raw.endswith("ss") and len(raw) > 3 else raw
        words = {word}
        # "milk" should flag ghee, but "ghee" alone must not flag every milk product.
        for group in _ALLERGY_SYNONYMS:
            if word in {"peanut", "groundnut"} and "cashew" in group:
                continue
            if word in {"milk", "dairy", "lactose", "wheat", "gluten", "nut", "peanut", "groundnut", "sesame", "gingelly", "til", "soy", "soya"} and word in group:
                words |= group
        words.discard("til")  # too short to match inside other words safely
        words.discard("nut")  # would match coconut and nutmeg
        terms[word] = words or {word}
    return terms


@router.get("/allergy-warnings")
def allergy_warnings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == current_user.id).first()
    allergy_notes = (profile.allergy_notes if profile else "").lower()
    if not allergy_notes:
        return {"warnings": {}}

    terms = _allergy_terms(allergy_notes)
    warnings = {}
    dishes = db.query(Dish).filter(Dish.is_active.is_(True)).all()
    for dish in dishes:
        matches = []
        dish_text = f"{dish.name} {dish.description}".lower()
        for term, words in terms.items():
            if any(word in dish_text for word in words):
                matches.append(term)
        recipes = db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish.id).all()
        for recipe in recipes:
            ingredient_name = recipe.ingredient.name.lower()
            for term, words in terms.items():
                if term not in matches and any(word in ingredient_name for word in words):
                    matches.append(term)
        if matches:
            warnings[str(dish.id)] = sorted(set(matches))
    return {"warnings": warnings}


@router.post("/account/email/request")
async def request_email_change(
    payload: EmailChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    email = payload.email.strip().lower()
    if email == current_user.email.lower():
        raise HTTPException(status_code=409, detail="This is already the email on your account.")
    if db.query(User.id).filter(User.email == email, User.id != current_user.id).first():
        raise HTTPException(status_code=409, detail="That email is already in use.")
    _enforce_contact_change_rate_limit(request, email)
    result = await EmailService.send_otp_for_request(db, email, request.scope.get("env"))
    if result["status"] != "sent":
        code = 429 if result["status"] == "cooldown" else 503
        raise HTTPException(status_code=code, detail=result.get("message", "Unable to send verification code."))
    return {"status": "sent", "email": email, "message": "Verification code sent."}


@router.post("/account/email/confirm")
def confirm_email_change(
    payload: EmailChangeConfirm,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    email = payload.email.strip().lower()
    if db.query(User.id).filter(User.email == email, User.id != current_user.id).first():
        raise HTTPException(status_code=409, detail="That email is already in use.")
    if not EmailService.verify_otp(db, email, payload.otp):
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    current_user.email = email
    db.commit()
    return {"status": "verified", "email": email}


@router.post("/account/phone/request")
async def request_phone_change(
    payload: PhoneChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    phone = _normalize_phone(payload.phone)
    if len(phone.lstrip("+")) < 8:
        raise HTTPException(status_code=422, detail="A valid mobile number is required.")
    if phone == current_user.mobile_number:
        raise HTTPException(status_code=409, detail="This is already the phone number on your account.")
    if db.query(User.id).filter(User.mobile_number == phone, User.id != current_user.id).first():
        raise HTTPException(status_code=409, detail="That phone number is already in use.")
    _enforce_contact_change_rate_limit(request, phone)
    result = await SMSService.send_otp_for_request(db, phone)
    if result["status"] != "sent":
        code = 429 if result["status"] == "cooldown" else 503
        raise HTTPException(status_code=code, detail=result.get("message", "Unable to send verification code."))
    return {"status": "sent", "phone": phone, "message": "Verification code sent."}


@router.post("/account/phone/confirm")
def confirm_phone_change(
    payload: PhoneChangeConfirm,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    phone = _normalize_phone(payload.phone)
    if db.query(User.id).filter(User.mobile_number == phone, User.id != current_user.id).first():
        raise HTTPException(status_code=409, detail="That phone number is already in use.")
    if not SMSService.verify_otp(db, phone, payload.otp):
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    current_user.mobile_number = phone
    db.commit()
    return {"status": "verified", "phone": phone}


@router.post("/account/password")
def change_password(
    payload: PasswordChange,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    if not verify_password(payload.current_password, current_user.password_hash, db):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    _check_new_password(payload.new_password)
    if verify_password(payload.new_password, current_user.password_hash, db):
        raise HTTPException(status_code=422, detail="Choose a password you have not used before.")
    current_user.password_hash = hash_password(payload.new_password, db)
    current_user.token_version += 1
    now = datetime.now(timezone.utc)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == current_user.id,
        PasswordResetToken.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    db.query(AdminMFAChallenge).filter(
        AdminMFAChallenge.user_id == current_user.id,
        AdminMFAChallenge.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    db.commit()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, samesite="lax")
    return {"status": "changed", "message": "Password changed. Sign in again with your new password."}


@router.get("/account/export")
def export_account_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == current_user.id).first()
    addresses = db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).all()
    orders = db.query(Order).filter(Order.user_id == current_user.id).order_by(Order.placed_at.desc()).all()
    tickets = db.query(SupportTicket).filter(SupportTicket.user_id == current_user.id).all()
    notifications = db.query(Notification).filter(
        Notification.user_id == current_user.id
    ).order_by(Notification.created_at.desc()).all()
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "account": {
            "id": current_user.id,
            "username": current_user.username,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "phone": current_user.mobile_number,
            "created_at": iso_utc(current_user.created_at),
        },
        "profile": {
            "age": profile.age,
            "sex": profile.sex,
            "favorite_dishes": json.loads(profile.favorite_dishes or "[]"),
            "dietary_preferences": profile.dietary_preferences,
            "allergy_notes": profile.allergy_notes,
            "communication_preferences": profile.communication_preferences,
            "order_email_notifications": profile.order_email_notifications,
            "order_sms_notifications": profile.order_sms_notifications,
        } if profile else None,
        "addresses": [
            {
                "label": item.label, "house_flat": item.house_flat, "street": item.street,
                "area": item.area, "city": item.city, "pin_code": item.pin_code,
                "landmark": item.landmark, "delivery_instructions": item.delivery_instructions,
                "is_default": item.is_default,
            }
            for item in addresses
        ],
        "orders": [
            {
                "id": order.id,
                "daily_menu_id": order.daily_menu_id,
                "status": order.status,
                "confirmation_status": order.confirmation_status,
                "confirmed_at": iso_utc(order.confirmed_at),
                "cancelled_at": iso_utc(order.cancelled_at),
                "status_updated_at": iso_utc(order.status_updated_at),
                "payment_status": order.payment_status,
                "payment_provider": order.payment_provider,
                "payment_reference": order.payment_reference,
                "refund_status": order.refund_status,
                "refund_amount": float(order.refund_amount or 0),
                "refund_reason": order.refund_reason,
                "refund_requested_at": iso_utc(order.refund_requested_at),
                "placed_at": iso_utc(order.placed_at),
                "delivery_address": order.delivery_address,
                "customer_email": order.customer_email,
                "customer_phone": order.customer_phone,
                "notes": order.notes,
                "gst_rate_percent": float(order.gst_rate_percent) if order.gst_rate_percent is not None else None,
                "delivery_fee": float(order.delivery_fee or 0),
                "other_fees": float(order.other_fees or 0),
                "items": [
                    {
                        "dish_id": item.dish_id,
                        "dish": item.dish.name,
                        "quantity": item.quantity,
                        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                        "notes": item.notes,
                    }
                    for item in order.items
                ],
            }
            for order in orders
        ],
        "support_tickets": [
            {
                "id": ticket.id, "subject": ticket.subject, "category": ticket.category,
                "status": ticket.status, "order_id": ticket.order_id,
                "feedback_rating": ticket.feedback_rating,
                "feedback": ticket.feedback, "created_at": iso_utc(ticket.created_at),
                "updated_at": iso_utc(ticket.updated_at),
                "resolved_at": iso_utc(ticket.resolved_at),
                "closed_at": iso_utc(ticket.closed_at),
                "messages": [
                    {
                        "sender_user_id": message.sender_user_id,
                        "sender_name": message.sender.full_name if message.sender else message.sender_role.title(),
                        "sender_role": message.sender_role, "message": message.message,
                        "created_at": iso_utc(message.created_at),
                        "attachments": [
                            {
                                "id": attachment.id,
                                "file_name": attachment.file_name,
                                "content_type": attachment.content_type,
                                "content_base64": base64.b64encode(attachment.content).decode("ascii"),
                            }
                            for attachment in message.attachments
                        ],
                    }
                    for message in ticket.messages
                ],
            }
            for ticket in tickets
        ],
        "notifications": [
            {
                "category": notification.category,
                "title": notification.title,
                "message": notification.message,
                "entity_type": notification.entity_type,
                "entity_id": notification.entity_id,
                "is_read": notification.is_read,
                "created_at": iso_utc(notification.created_at),
            }
            for notification in notifications
        ],
    }


@router.delete("/account")
def delete_account(
    payload: AccountDeletion,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_customer(current_user)
    if payload.confirmation != "DELETE ACCOUNT":
        raise HTTPException(status_code=422, detail="Type DELETE ACCOUNT to confirm.")
    if not verify_password(payload.current_password, current_user.password_hash, db):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    user_id = current_user.id
    old_email = current_user.email
    old_phone = current_user.mobile_number
    orders = db.query(Order).filter(Order.user_id == user_id).all()
    order_ids = [order.id for order in orders]
    if order_ids:
        db.query(OrderNotificationOutbox).filter(
            OrderNotificationOutbox.order_id.in_(order_ids)
        ).delete(synchronize_session=False)
    for order in orders:
        order.user_id = None
        order.customer_name = "Deleted customer"
        order.customer_email = None
        order.customer_phone = None
        order.delivery_address = None
        order.notes = ""
    for ticket in db.query(SupportTicket).filter(SupportTicket.user_id == user_id).all():
        db.delete(ticket)
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == user_id).first()
    if profile:
        db.delete(profile)
    if old_email:
        db.query(EmailOTPChallenge).filter(EmailOTPChallenge.email == old_email).delete()
    if old_phone:
        db.query(OTPChallenge).filter(OTPChallenge.mobile_number == old_phone).delete()
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).delete()
    db.query(AdminMFAChallenge).filter(AdminMFAChallenge.user_id == user_id).delete()
    db.query(Notification).filter(Notification.user_id == user_id).delete()
    db.query(AuditLog).filter(AuditLog.actor_user_id == user_id).update(
        {"actor_user_id": None, "payload": "{}"}
    )
    db.query(AuditLog).filter(
        AuditLog.entity_type == "user", AuditLog.entity_id == user_id
    ).update({"entity_id": 0, "payload": "{}"})
    db.delete(current_user)
    db.commit()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, samesite="lax")
    return {"status": "deleted", "message": "Your account was permanently deleted and personal profile data removed."}
