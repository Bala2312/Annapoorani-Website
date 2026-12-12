import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.permissions import Role
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_SECURE,
    create_access_token,
    create_csrf_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.core.config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ADMIN_VERIFICATION_EMAIL,
    ADMIN_VERIFICATION_PHONE,
    ALLOW_STAFF_REGISTRATION,
    APP_ENV,
    AUTH_RATE_LIMIT,
    AUTH_RATE_WINDOW_SECONDS,
    OTP_RATE_LIMIT,
    SMS_CONFIGURED,
)
from app.core.rate_limit import RateLimiter, RateLimitBackendUnavailable, create_rate_limiter
from app.db.session import get_db
from app.models.role import Role as RoleModel
from app.models.user import User
from app.services.sms_service import SMSService
from app.services.audit_service import AuditService
from app.services.email_service import EmailService
from app.core.security import require_permission

router = APIRouter()
login_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "login-ip")
login_identifier_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "login-identifier")
otp_ip_limiter = create_rate_limiter(OTP_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-ip")
otp_phone_limiter = create_rate_limiter(OTP_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-phone")
otp_verify_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-verify-ip")
otp_verify_phone_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-verify-phone")


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=150)
    mobile_number: str = Field(..., min_length=8, max_length=20)
    email: EmailStr
    password: str = Field(..., min_length=8)
    otp: str | None = Field(default=None, min_length=4, max_length=12)
    verification_channel: Literal["email", "sms"] = "sms"
    account_type: Literal["customer", "staff", "admin"] = "customer"


class OTPRequest(BaseModel):
    mobile_number: str = Field(..., min_length=8, max_length=20)


class OTPVerifyRequest(BaseModel):
    mobile_number: str = Field(..., min_length=8, max_length=20)
    otp: str = Field(..., min_length=4, max_length=12)


class EmailOTPRequest(BaseModel):
    email: EmailStr


class EmailOTPVerifyRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=4, max_length=12)


class AdminProvisionRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=150)
    mobile_number: str = Field(..., min_length=8, max_length=20)
    email: EmailStr
    password: str = Field(..., min_length=12)
    role: Literal["manager", "staff", "admin", "chef", "procurement", "scheduler"] = "staff"
    email_otp: str = Field(..., min_length=4, max_length=12)
    sms_otp: str | None = Field(default=None, min_length=4, max_length=12)


@router.get("/health")
def auth_health():
    return {"status": "auth module ready"}


def normalize_mobile_number(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) < 8:
        return None
    if value.startswith("+"):
        return f"+{digits}"
    return digits


def _enforce_rate_limit(request: Request, identity: str, *limiters: RateLimiter) -> None:
    client_ip = request.client.host if request.client else "unknown"
    try:
        retry_after = [
            remaining
            for limiter, key in ((limiters[0], client_ip), (limiters[1], identity))
            if (remaining := limiter.check(key)) is not None
        ]
    except RateLimitBackendUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is temporarily unavailable.",
        ) from exc
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts. Please wait before trying again.",
            headers={"Retry-After": str(max(retry_after))},
        )


def ensure_default_admin(db: Session) -> None:
    """Create a safe local admin bootstrap for development and test runs.

    Production and staging should still require explicit admin provisioning.
    """
    if APP_ENV in {"production", "staging"}:
        return

    default_username = os.getenv("DEFAULT_ADMIN_USERNAME", "admin")
    default_password = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin123")

    role = db.query(RoleModel).filter(RoleModel.name == Role.ADMIN.value).first()
    if not role:
        role = RoleModel(name=Role.ADMIN.value, description="Platform administrator")
        db.add(role)
        db.flush()

    user = db.query(User).filter(User.username == default_username).first()
    if not user:
        db.add(
            User(
                username=default_username,
                email=f"{default_username}@cloudkitchen.local",
                mobile_number=None,
                password_hash=hash_password(default_password),
                full_name="Kitchen Admin",
                role_id=role.id,
                is_active=True,
                otp_verified=True,
            )
        )
        db.commit()


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    _enforce_rate_limit(request, payload.username.strip().lower(), login_ip_limiter, login_identifier_limiter)
    ensure_default_admin(db)
    identifier = payload.username.strip()
    user = None
    if identifier.isdigit():
        user = db.query(User).filter(User.id == int(identifier)).first()
    if user is None:
        user = db.query(User).filter(or_(User.username == identifier, User.email == identifier.lower())).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive")
    AuditService.write_log(db, action="login", entity_type="user", entity_id=user.id, actor_user_id=user.id, details={})
    db.commit()

    access_token = create_access_token(user.username, token_version=user.token_version)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        access_token,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE_NAME,
        create_csrf_token(),
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=False,
        secure=SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "username": user.username,
            "role": user.role.name if user.role else "staff",
            "name": user.full_name,
            "id": user.id,
        },
    }


@router.post("/logout")
def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    current_user.token_version += 1
    db.commit()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=SESSION_COOKIE_SECURE, samesite="lax")
    return {"status": "logged_out"}


@router.get("/session")
def current_session(response: Response, current_user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {
        "user": {
            "username": current_user.username,
            "role": current_user.role.name if current_user.role else "staff",
            "name": current_user.full_name,
            "id": current_user.id,
        }
    }


@router.post("/send-otp")
def send_otp(payload: OTPRequest, request: Request, db: Session = Depends(get_db)):
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")
    _enforce_rate_limit(request, normalized_mobile, otp_ip_limiter, otp_phone_limiter)

    result = SMSService.send_otp(db, normalized_mobile)
    if result.get("status") == "config_required":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=result.get("message", "SMS OTP provider is not configured.")
        )
    return result


@router.post("/verify-otp")
def verify_otp(payload: OTPVerifyRequest, request: Request, db: Session = Depends(get_db)):
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")
    _enforce_rate_limit(request, normalized_mobile, otp_verify_ip_limiter, otp_verify_phone_limiter)

    valid = SMSService.verify_otp(db, normalized_mobile, payload.otp)
    if not valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    return {"status": "verified", "mobile_number": normalized_mobile}


@router.post("/send-email-otp")
def send_email_otp(payload: EmailOTPRequest, request: Request, db: Session = Depends(get_db)):
    normalized_email = payload.email.lower()
    _enforce_rate_limit(request, normalized_email, otp_ip_limiter, otp_verify_phone_limiter)
    result = EmailService.send_otp(db, normalized_email)
    if result.get("status") == "config_required":
        raise HTTPException(status_code=503, detail=result.get("message", "Email OTP delivery is not configured."))
    if result.get("status") in {"cooldown", "delivery_failed"}:
        raise HTTPException(status_code=429 if result["status"] == "cooldown" else 503, detail=result.get("message"))
    return result


@router.post("/verify-email-otp")
def verify_email_otp(payload: EmailOTPVerifyRequest, request: Request, db: Session = Depends(get_db)):
    normalized_email = payload.email.lower()
    _enforce_rate_limit(request, normalized_email, otp_verify_ip_limiter, otp_verify_phone_limiter)
    if not EmailService.verify_otp(db, normalized_email, payload.otp):
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    return {"status": "verified", "email": normalized_email}


@router.post("/admin/request-otp")
def request_admin_provisioning_otp(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_name = current_user.role.name if current_user.role else ""
    if role_name != Role.ADMIN.value:
        raise HTTPException(status_code=403, detail="Only an existing administrator can provision accounts.")
    _enforce_rate_limit(
        request,
        ADMIN_VERIFICATION_EMAIL,
        otp_ip_limiter,
        otp_phone_limiter,
    )
    channels = []
    email_result = EmailService.send_otp(db, ADMIN_VERIFICATION_EMAIL)
    if email_result["status"] == "sent":
        channels.append("email")
    sms_result = SMSService.send_otp(db, ADMIN_VERIFICATION_PHONE)
    if sms_result["status"] == "sent":
        channels.append("sms")
    if not channels:
        raise HTTPException(
            status_code=503,
            detail="No verified OTP channel is configured. Configure Gmail SMTP or Twilio.",
        )
    return {
        "status": "sent",
        "channels": channels,
        "email": ADMIN_VERIFICATION_EMAIL,
        "phone": ADMIN_VERIFICATION_PHONE,
    }


@router.post("/admin/provision")
def provision_admin_or_staff(
    payload: AdminProvisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_name = current_user.role.name if current_user.role else ""
    if role_name != Role.ADMIN.value:
        raise HTTPException(status_code=403, detail="Only an existing administrator can provision accounts.")
    if len(payload.password) < 12 or not any(char.isupper() for char in payload.password) or not any(char.islower() for char in payload.password) or not any(char.isdigit() for char in payload.password):
        raise HTTPException(status_code=422, detail="Password must be at least 12 characters and include upper-case, lower-case, and a number")
    if not EmailService.verify_otp(db, ADMIN_VERIFICATION_EMAIL, payload.email_otp):
        raise HTTPException(status_code=400, detail="Invalid or expired official email OTP")
    if SMS_CONFIGURED:
        if payload.sms_otp is None or not SMSService.verify_otp(db, ADMIN_VERIFICATION_PHONE, payload.sms_otp):
            raise HTTPException(status_code=400, detail="Invalid or expired official phone OTP")
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")
    if db.query(User).filter(User.username == payload.username.strip()).first():
        raise HTTPException(status_code=409, detail="Username is already registered")
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    if db.query(User).filter(User.mobile_number == normalized_mobile).first():
        raise HTTPException(status_code=409, detail="Mobile number is already registered")
    role = db.query(RoleModel).filter(RoleModel.name == payload.role).first()
    if not role:
        role = RoleModel(name=payload.role, description=f"{payload.role.title()} role")
        db.add(role)
        db.flush()
    user = User(
        username=payload.username.strip(),
        email=payload.email.lower(),
        mobile_number=normalized_mobile,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=role.id,
        is_active=True,
        otp_verified=True,
        otp_expires_at=None,
    )
    db.add(user)
    db.flush()
    AuditService.write_log(
        db,
        action="admin_provisioned_user",
        entity_type="user",
        entity_id=user.id,
        actor_user_id=current_user.id,
        details={"username": user.username, "role": role.name},
    )
    db.commit()
    db.refresh(user)
    return {"status": "created", "user": {"id": user.id, "username": user.username, "role": role.name}}


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if payload.account_type != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff and administrator accounts require owner-approved provisioning.",
        )

    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")

    if len(payload.password) < 12 or not any(char.isupper() for char in payload.password) or not any(char.islower() for char in payload.password) or not any(char.isdigit() for char in payload.password):
        raise HTTPException(status_code=422, detail="Password must be at least 12 characters and include upper-case, lower-case, and a number")

    username_taken = db.query(User).filter(User.username == payload.username).first()
    email_taken = db.query(User).filter(User.email == payload.email.lower()).first()
    mobile_taken = db.query(User).filter(User.mobile_number == normalized_mobile).first()
    if username_taken or email_taken or mobile_taken:
        raise HTTPException(status_code=409, detail="Username, email, or mobile number is already registered")

    if payload.otp is None:
        raise HTTPException(status_code=400, detail="OTP verification is required before account activation")
    if payload.verification_channel == "email":
        verified = EmailService.verify_otp(db, payload.email.lower(), payload.otp)
        if not verified:
            verified = EmailService.has_recent_verified_challenge(db, payload.email.lower())
        if not verified:
            raise HTTPException(status_code=400, detail="Invalid or expired email OTP")
    else:
        verified = SMSService.verify_otp(db, normalized_mobile, payload.otp)
        if not verified:
            verified = SMSService.has_recent_verified_challenge(db, normalized_mobile)
        if not verified:
            raise HTTPException(status_code=400, detail="Invalid or expired SMS OTP")

    role = db.query(RoleModel).filter(RoleModel.name == Role.CUSTOMER.value).first()
    if not role:
        role = RoleModel(name=Role.CUSTOMER.value, description="Public customer role")
        db.add(role)
        db.flush()

    user = User(
        username=payload.username.strip(),
        email=payload.email.lower(),
        mobile_number=normalized_mobile,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=role.id,
        is_active=True,
        otp_verified=True,
        otp_expires_at=None,
    )
    db.add(user)
    db.flush()
    AuditService.write_log(db, action="signup", entity_type="user", entity_id=user.id, actor_user_id=user.id, details={"username": user.username})
    db.commit()
    db.refresh(user)
    return {
        "message": "User registered successfully",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": role.name,
        },
    }
