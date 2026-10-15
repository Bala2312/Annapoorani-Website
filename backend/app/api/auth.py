import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.permissions import Role
from app.core.security import create_access_token, hash_password, verify_password
from app.core.config import APP_ENV
from app.db.session import get_db
from app.models.role import Role as RoleModel
from app.models.user import User
from app.services.sms_service import SMSService
from app.services.audit_service import AuditService

router = APIRouter()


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


class OTPRequest(BaseModel):
    mobile_number: str = Field(..., min_length=8, max_length=20)


class OTPVerifyRequest(BaseModel):
    mobile_number: str = Field(..., min_length=8, max_length=20)
    otp: str = Field(..., min_length=4, max_length=12)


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
def login(payload: LoginRequest, db: Session = Depends(get_db)):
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

    return {
        "access_token": create_access_token(user.username),
        "token_type": "bearer",
        "user": {
            "username": user.username,
            "role": user.role.name if user.role else "staff",
            "name": user.full_name,
            "id": user.id,
        },
    }


@router.post("/send-otp")
def send_otp(payload: OTPRequest, db: Session = Depends(get_db)):
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")

    result = SMSService.send_otp(db, normalized_mobile)
    if result.get("status") == "config_required":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=result.get("message", "SMS OTP provider is not configured.")
        )
    return result


@router.post("/verify-otp")
def verify_otp(payload: OTPVerifyRequest, db: Session = Depends(get_db)):
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")

    valid = SMSService.verify_otp(db, normalized_mobile, payload.otp)
    if not valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    return {"status": "verified", "mobile_number": normalized_mobile}


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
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
    if not SMSService.verify_otp(db, normalized_mobile, payload.otp) and not SMSService.has_recent_verified_challenge(db, normalized_mobile):
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    role = db.query(RoleModel).filter(RoleModel.name == Role.STAFF.value).first()
    if not role:
        role = RoleModel(name=Role.STAFF.value, description="General staff role")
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
