import os
import hashlib
import json
import secrets
from typing import Literal
from datetime import datetime, timedelta, timezone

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
    create_scoped_token,
    decode_scoped_token,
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
    ADMIN_MFA_REQUIRED,
    AUTH_RATE_LIMIT,
    AUTH_RATE_WINDOW_SECONDS,
    CUSTOMER_PASSWORD_RESET_TTL_MINUTES,
    DEPLOYMENT_ENV,
    PUBLIC_APP_URL,
    OTP_RATE_LIMIT,
    SMS_CONFIGURED,
)
from app.core.rate_limit import RateLimiter, RateLimitBackendUnavailable, create_rate_limiter
from app.db.session import get_db
from app.models.role import Role as RoleModel
from app.models.user import AdminMFAChallenge, PasswordResetToken, User
from app.services.sms_service import SMSService
from app.services.audit_service import AuditService
from app.services.email_service import EmailService
from app.core.security import require_permission
from app.core.mfa import (
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_totp_secret,
    matching_totp_counter,
    totp_uri,
)
from app.ops.monitoring import report_message

router = APIRouter()
login_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "login-ip")
login_identifier_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "login-identifier")
otp_ip_limiter = create_rate_limiter(OTP_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-ip")
otp_phone_limiter = create_rate_limiter(OTP_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-phone")
otp_verify_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-verify-ip")
otp_verify_phone_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "otp-verify-phone")
password_reset_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "password-reset-ip")
password_reset_identity_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "password-reset-identity")
mfa_verify_ip_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "mfa-verify-ip")
mfa_verify_identity_limiter = create_rate_limiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS, "mfa-verify-identity")


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(..., min_length=32, max_length=256)
    new_password: str = Field(..., min_length=6, max_length=128)


class MFASetupRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)


class MFACodeRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=64)


class MFAChallengeRequest(BaseModel):
    challenge_token: str = Field(..., min_length=32, max_length=2048)
    code: str = Field(..., min_length=6, max_length=64)


class MFAEnrollmentChallengeRequest(BaseModel):
    challenge_token: str = Field(..., min_length=32, max_length=2048)


class MFADisableRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    code: str = Field(..., min_length=6, max_length=64)


def _is_admin(user: User) -> bool:
    return bool(user.role and user.role.name == Role.ADMIN.value)


def _issue_session(user: User, response: Response, db: Session) -> dict:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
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


def _issue_admin_challenge(db: Session, user: User, purpose: str) -> str:
    now = datetime.now(timezone.utc)
    db.query(AdminMFAChallenge).filter(
        (AdminMFAChallenge.expires_at <= now) | AdminMFAChallenge.consumed_at.is_not(None)
    ).delete(synchronize_session=False)
    token = create_scoped_token(str(user.id), purpose, expires_delta=300)
    db.add(
        AdminMFAChallenge(
            user_id=user.id,
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            purpose=purpose,
            expires_at=now + timedelta(minutes=5),
        )
    )
    db.commit()
    return token


def _find_admin_challenge(db: Session, token: str, purpose: str) -> tuple[User, AdminMFAChallenge]:
    subject = decode_scoped_token(token, purpose)
    if subject is None or not subject.isdigit():
        raise HTTPException(status_code=401, detail="Invalid or expired administrator verification.")
    challenge = (
        db.query(AdminMFAChallenge)
        .filter(
            AdminMFAChallenge.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest(),
            AdminMFAChallenge.purpose == purpose,
            AdminMFAChallenge.consumed_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    now = datetime.now(timezone.utc)
    expires_at = challenge.expires_at if challenge else None
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if challenge is None or expires_at <= now or challenge.user_id != int(subject):
        raise HTTPException(status_code=401, detail="Invalid or expired administrator verification.")
    user = db.get(User, challenge.user_id)
    if user is None or not user.is_active or not _is_admin(user):
        raise HTTPException(status_code=401, detail="Invalid or expired administrator verification.")
    return user, challenge


def _require_mfa_rate_limit(request: Request, identity: str) -> None:
    _enforce_rate_limit(request, identity, mfa_verify_ip_limiter, mfa_verify_identity_limiter)


def _validate_password(password: str) -> None:
    if (
        len(password) < 12
        or not any(char.isupper() for char in password)
        or not any(char.islower() for char in password)
        or not any(char.isdigit() for char in password)
    ):
        raise HTTPException(
            status_code=422,
            detail="Password must be at least 12 characters and include upper-case, lower-case, and a number.",
        )


def _start_mfa_enrollment(user: User) -> dict:
    expiry = user.mfa_pending_expires_at
    if expiry and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if user.mfa_pending_secret_encrypted and expiry and expiry > datetime.now(timezone.utc):
        secret = decrypt_totp_secret(user.mfa_pending_secret_encrypted)
    else:
        secret = generate_totp_secret()
        user.mfa_pending_secret_encrypted = encrypt_totp_secret(secret)
        user.mfa_pending_expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    return {"secret": secret, "otpauth_uri": totp_uri(secret, user.email or user.username)}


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
    if APP_ENV in {"production", "staging"} or DEPLOYMENT_ENV in {"production", "staging"}:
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
                password_hash=hash_password(default_password, db),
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
    if not user or not verify_password(payload.password, user.password_hash, db):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive")
    response.headers["Cache-Control"] = "no-store"
    # Username + password is enough unless the deployment turns admin MFA back on.
    if _is_admin(user) and ADMIN_MFA_REQUIRED:
        purpose = "admin_mfa_login" if user.mfa_enabled else "admin_mfa_enroll"
        challenge = _issue_admin_challenge(db, user, purpose)
        return {
            "mfa_required": user.mfa_enabled,
            "mfa_setup_required": not user.mfa_enabled,
            "challenge_token": challenge,
        }
    return _issue_session(user, response, db)


@router.post("/password-reset/request")
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    normalized_email = payload.email.lower()
    _enforce_rate_limit(
        request,
        normalized_email,
        password_reset_ip_limiter,
        password_reset_identity_limiter,
    )
    user = db.query(User).filter(User.email == normalized_email, User.is_active.is_(True)).first()
    now = datetime.now(timezone.utc)
    db.query(PasswordResetToken).filter(
        (PasswordResetToken.expires_at <= now) | PasswordResetToken.consumed_at.is_not(None)
    ).delete(synchronize_session=False)
    worker_env = request.scope.get("env")
    if user and EmailService.is_configured_for_request(worker_env):
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.consumed_at.is_(None),
        ).update({"consumed_at": now}, synchronize_session=False)
        token = secrets.token_urlsafe(32)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                expires_at=now + timedelta(minutes=CUSTOMER_PASSWORD_RESET_TTL_MINUTES),
            )
        )
        db.commit()
        reset_url = f"{PUBLIC_APP_URL}/pages/login.html#reset_token={token}"
        try:
            await EmailService.send_email_async(
                recipient=user.email,
                subject="Reset your Annapoorani account password",
                body=(
                    "A password reset was requested for your account. "
                    f"Use this one-time link within {CUSTOMER_PASSWORD_RESET_TTL_MINUTES} minutes:\n{reset_url}\n"
                    "If you did not request this, you can ignore this email."
                ),
                worker_env=worker_env,
            )
        except Exception as exc:
            report_message(
                "Customer password reset email delivery failed.",
                {"error_type": type(exc).__name__},
            )
    return {
        "message": "If an active account matches that email address, password reset instructions will be sent."
    }


@router.post("/password-reset/confirm")
def confirm_password_reset(
    payload: PasswordResetConfirm,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    validate_customer_password(payload.new_password)
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    _enforce_rate_limit(
        request,
        token_hash,
        password_reset_ip_limiter,
        password_reset_identity_limiter,
    )
    reset = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash, PasswordResetToken.consumed_at.is_(None))
        .with_for_update()
        .first()
    )
    now = datetime.now(timezone.utc)
    expires_at = reset.expires_at if reset else None
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if reset is None or expires_at <= now:
        raise HTTPException(status_code=400, detail="This password reset link is invalid or expired.")
    user = db.get(User, reset.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="This password reset link is invalid or expired.")
    if not (user.role and user.role.name == Role.CUSTOMER.value):
        _validate_password(payload.new_password)
    reset.consumed_at = now
    user.password_hash = hash_password(payload.new_password, db)
    user.token_version += 1
    db.query(AdminMFAChallenge).filter(
        AdminMFAChallenge.user_id == user.id,
        AdminMFAChallenge.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    AuditService.write_log(
        db,
        action="password_reset",
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
        details={},
    )
    db.commit()
    return {"message": "Password reset successfully. You can now sign in with your new password."}


def _consume_recovery_code(user: User, submitted_code: str) -> bool:
    hashes = json.loads(user.mfa_recovery_codes or "[]")
    candidate = hashlib.sha256(submitted_code.encode("utf-8")).hexdigest()
    for index, code_hash in enumerate(hashes):
        if secrets.compare_digest(candidate, code_hash):
            hashes.pop(index)
            user.mfa_recovery_codes = json.dumps(hashes)
            return True
    return False


def _valid_totp_or_recovery(user: User, encrypted_secret: str, code: str) -> bool:
    counter = matching_totp_counter(decrypt_totp_secret(encrypted_secret), code)
    if counter is not None:
        if user.mfa_last_totp_counter is not None and counter <= user.mfa_last_totp_counter:
            return False
        user.mfa_last_totp_counter = counter
        return True
    return _consume_recovery_code(user, code)


def _enable_mfa(user: User) -> list[str]:
    if not user.mfa_pending_secret_encrypted:
        raise HTTPException(status_code=409, detail="Start administrator MFA enrollment first.")
    expiry = user.mfa_pending_expires_at
    if expiry and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry is None or expiry <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Administrator MFA enrollment has expired. Start again.")
    codes = [secrets.token_urlsafe(12) for _ in range(8)]
    user.mfa_secret_encrypted = user.mfa_pending_secret_encrypted
    user.mfa_pending_secret_encrypted = None
    user.mfa_pending_expires_at = None
    user.mfa_recovery_codes = json.dumps(
        [hashlib.sha256(code.encode("utf-8")).hexdigest() for code in codes]
    )
    user.mfa_enabled = True
    return codes


@router.get("/admin/mfa/status")
def admin_mfa_status(current_user: User = Depends(get_current_user)):
    if not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return {"enabled": current_user.mfa_enabled, "required": ADMIN_MFA_REQUIRED}


@router.post("/admin/mfa/setup")
def setup_admin_mfa(
    payload: MFASetupRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    if not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    if current_user.mfa_enabled:
        raise HTTPException(status_code=409, detail="Administrator MFA is already enabled.")
    if not verify_password(payload.current_password, current_user.password_hash, db):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    enrollment = _start_mfa_enrollment(current_user)
    db.commit()
    return enrollment


@router.post("/admin/mfa/confirm")
def confirm_admin_mfa(
    payload: MFACodeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    if not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    if not current_user.mfa_pending_secret_encrypted:
        raise HTTPException(status_code=409, detail="Start administrator MFA enrollment first.")
    pending_secret = decrypt_totp_secret(current_user.mfa_pending_secret_encrypted)
    _require_mfa_rate_limit(request, str(current_user.id))
    counter = matching_totp_counter(pending_secret, payload.code)
    if counter is None:
        raise HTTPException(status_code=400, detail="Invalid authenticator code.")
    current_user.mfa_last_totp_counter = counter
    recovery_codes = _enable_mfa(current_user)
    AuditService.write_log(
        db,
        action="admin_mfa_enabled",
        entity_type="user",
        entity_id=current_user.id,
        actor_user_id=current_user.id,
        details={"recovery_code_count": len(recovery_codes)},
    )
    db.commit()
    return {"enabled": True, "recovery_codes": recovery_codes}


@router.post("/admin/mfa/setup-login")
def setup_admin_mfa_from_login(
    payload: MFAEnrollmentChallengeRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    user, _ = _find_admin_challenge(db, payload.challenge_token, "admin_mfa_enroll")
    enrollment = _start_mfa_enrollment(user)
    db.commit()
    return enrollment


@router.post("/admin/mfa/confirm-login")
def confirm_admin_mfa_from_login(
    payload: MFAChallengeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    user, challenge = _find_admin_challenge(db, payload.challenge_token, "admin_mfa_enroll")
    _require_mfa_rate_limit(request, str(user.id))
    if not user.mfa_pending_secret_encrypted:
        raise HTTPException(status_code=409, detail="Start administrator MFA enrollment first.")
    secret = decrypt_totp_secret(user.mfa_pending_secret_encrypted)
    counter = matching_totp_counter(secret, payload.code)
    if counter is None:
        raise HTTPException(status_code=400, detail="Invalid authenticator code.")
    user.mfa_last_totp_counter = counter
    recovery_codes = _enable_mfa(user)
    challenge.consumed_at = datetime.now(timezone.utc)
    result = _issue_session(user, response, db)
    result["recovery_codes"] = recovery_codes
    return result


@router.post("/admin/mfa/verify-login")
def verify_admin_mfa_login(
    payload: MFAChallengeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    user, challenge = _find_admin_challenge(db, payload.challenge_token, "admin_mfa_login")
    _require_mfa_rate_limit(request, str(user.id))
    if not user.mfa_enabled or not user.mfa_secret_encrypted:
        raise HTTPException(status_code=401, detail="Administrator MFA is not configured.")
    if not _valid_totp_or_recovery(user, user.mfa_secret_encrypted, payload.code):
        raise HTTPException(status_code=400, detail="Invalid authenticator or recovery code.")
    challenge.consumed_at = datetime.now(timezone.utc)
    return _issue_session(user, response, db)


@router.post("/admin/mfa/disable")
def disable_admin_mfa(
    payload: MFADisableRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    if ADMIN_MFA_REQUIRED:
        raise HTTPException(status_code=403, detail="Administrator MFA is required in this deployment.")
    if not verify_password(payload.current_password, current_user.password_hash, db):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if not current_user.mfa_enabled or not current_user.mfa_secret_encrypted:
        raise HTTPException(status_code=409, detail="Administrator MFA is not enabled.")
    _require_mfa_rate_limit(request, str(current_user.id))
    if not _valid_totp_or_recovery(current_user, current_user.mfa_secret_encrypted, payload.code):
        raise HTTPException(status_code=400, detail="Invalid authenticator or recovery code.")
    current_user.mfa_enabled = False
    current_user.mfa_secret_encrypted = None
    current_user.mfa_last_totp_counter = None
    current_user.mfa_recovery_codes = "[]"
    AuditService.write_log(
        db,
        action="admin_mfa_disabled",
        entity_type="user",
        entity_id=current_user.id,
        actor_user_id=current_user.id,
        details={},
    )
    db.commit()
    return {"enabled": False}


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
async def send_otp(payload: OTPRequest, request: Request, db: Session = Depends(get_db)):
    normalized_mobile = normalize_mobile_number(payload.mobile_number)
    if not normalized_mobile:
        raise HTTPException(status_code=422, detail="A valid mobile number is required")
    _enforce_rate_limit(request, normalized_mobile, otp_ip_limiter, otp_phone_limiter)

    result = await SMSService.send_otp_for_request(db, normalized_mobile)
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
async def send_email_otp(payload: EmailOTPRequest, request: Request, db: Session = Depends(get_db)):
    normalized_email = payload.email.lower()
    _enforce_rate_limit(request, normalized_email, otp_ip_limiter, otp_verify_phone_limiter)
    result = await EmailService.send_otp_for_request(db, normalized_email, request.scope.get("env"))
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
async def request_admin_provisioning_otp(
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
    email_result = await EmailService.send_otp_for_request(db, ADMIN_VERIFICATION_EMAIL, request.scope.get("env"))
    if email_result["status"] == "sent":
        channels.append("email")
    sms_result = await SMSService.send_otp_for_request(db, ADMIN_VERIFICATION_PHONE)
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
        password_hash=hash_password(payload.password, db),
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
        password_hash=hash_password(payload.password, db),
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


# ---------------------------------------------------------------------------
# Customer sign-up (owner's flow, Dec 2026)
#   1. /customer/signup/start    email + mobile -> 6-digit code emailed
#   2. /customer/signup/verify   code -> short-lived signup token
#   3. /customer/signup/complete token + profile + address + username/password
#      -> account created and signed in.
# Only customers can create accounts here; staff and admins are provisioned.
# ---------------------------------------------------------------------------
SIGNUP_TOKEN_PURPOSE = "customer_signup"
SIGNUP_TOKEN_SECONDS = 30 * 60
CUSTOMER_PASSWORD_RULES = (
    "Password must be at least 6 characters with an upper-case letter, a lower-case letter, "
    "a number and a special character, and no spaces."
)


def validate_customer_password(password: str) -> None:
    if (
        len(password) < 6
        or any(char.isspace() for char in password)
        or not any(char.isupper() for char in password)
        or not any(char.islower() for char in password)
        or not any(char.isdigit() for char in password)
        or not any(not char.isalnum() for char in password)
    ):
        raise HTTPException(status_code=422, detail=CUSTOMER_PASSWORD_RULES)


class CustomerSignupStart(BaseModel):
    email: EmailStr
    mobile_number: str = Field(..., min_length=8, max_length=20)


class CustomerSignupVerify(CustomerSignupStart):
    otp: str = Field(..., min_length=4, max_length=12)


class CustomerSignupComplete(BaseModel):
    signup_token: str = Field(..., min_length=20, max_length=2000)
    full_name: str = Field(..., min_length=2, max_length=150)
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)
    alternate_phone: str = Field(default="", max_length=20)
    address_label: str = Field(default="Home", max_length=50)
    house_flat: str = Field(..., min_length=1, max_length=150)
    street: str = Field(..., min_length=2, max_length=255)
    area: str = Field(..., min_length=2, max_length=150)
    city: str = Field(..., min_length=2, max_length=100)
    pin_code: str = Field(..., pattern=r"^\d{6}$")
    landmark: str = Field(default="", max_length=255)
    delivery_instructions: str = Field(default="", max_length=500)
    dietary_preferences: str = Field(default="", max_length=200)
    allergy_notes: str = Field(default="", max_length=500)
    spice_level: int = Field(default=2, ge=0, le=4)
    order_email_notifications: bool = True


def _signup_identity(payload: CustomerSignupStart) -> tuple[str, str]:
    email = payload.email.lower().strip()
    mobile = normalize_mobile_number(payload.mobile_number)
    if not mobile or not 10 <= len(mobile.lstrip("+")) <= 13:
        raise HTTPException(status_code=422, detail="Enter a valid mobile number.")
    return email, mobile


def _signup_conflicts(db: Session, email: str, mobile: str) -> None:
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="This email already has an account. Please log in.")
    if db.query(User).filter(User.mobile_number == mobile).first():
        raise HTTPException(status_code=409, detail="This mobile number already has an account. Please log in.")


@router.post("/customer/signup/start")
async def customer_signup_start(payload: CustomerSignupStart, request: Request, db: Session = Depends(get_db)):
    email, mobile = _signup_identity(payload)
    _enforce_rate_limit(request, email, otp_ip_limiter, otp_phone_limiter)
    _signup_conflicts(db, email, mobile)
    result = await EmailService.send_otp_for_request(db, email, request.scope.get("env"))
    status_name = result.get("status")
    if status_name == "config_required":
        raise HTTPException(status_code=503, detail="Email verification is not set up yet. Please try again later.")
    if status_name == "cooldown":
        raise HTTPException(status_code=429, detail="A code was just sent. Please wait a minute before asking again.")
    if status_name == "delivery_failed":
        raise HTTPException(status_code=503, detail="We could not send the email. Check the address and try again.")
    return {"status": "sent", "email": email, "expires_in_minutes": 10}


@router.post("/customer/signup/verify")
def customer_signup_verify(payload: CustomerSignupVerify, request: Request, db: Session = Depends(get_db)):
    email, mobile = _signup_identity(payload)
    _enforce_rate_limit(request, email, otp_verify_ip_limiter, otp_verify_phone_limiter)
    _signup_conflicts(db, email, mobile)
    if not EmailService.verify_otp(db, email, payload.otp):
        raise HTTPException(status_code=400, detail="That code is wrong or has expired.")
    token = create_scoped_token(
        json.dumps({"email": email, "mobile": mobile}, separators=(",", ":")),
        SIGNUP_TOKEN_PURPOSE,
        expires_delta=SIGNUP_TOKEN_SECONDS,
    )
    return {"status": "verified", "signup_token": token, "email": email, "mobile_number": mobile}


@router.get("/customer/username-available")
def customer_username_available(username: str, db: Session = Depends(get_db)):
    name = username.strip()
    if len(name) < 3:
        return {"available": False}
    return {"available": db.query(User).filter(User.username == name).first() is None}


@router.post("/customer/signup/complete")
def customer_signup_complete(
    payload: CustomerSignupComplete,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    from app.models.customer_profile import CustomerAddress, CustomerProfile

    subject = decode_scoped_token(payload.signup_token, SIGNUP_TOKEN_PURPOSE)
    if not subject:
        raise HTTPException(status_code=401, detail="Your verification expired. Please verify your email again.")
    identity = json.loads(subject)
    email, mobile = identity["email"], identity["mobile"]
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=422, detail="The two passwords do not match.")
    validate_customer_password(payload.password)
    _signup_conflicts(db, email, mobile)
    username = payload.username.strip()
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="That username is taken. Try another one.")
    _enforce_rate_limit(request, email, otp_verify_ip_limiter, otp_verify_phone_limiter)

    role = db.query(RoleModel).filter(RoleModel.name == Role.CUSTOMER.value).first()
    if not role:
        role = RoleModel(name=Role.CUSTOMER.value, description="Public customer role")
        db.add(role)
        db.flush()
    user = User(
        username=username,
        email=email,
        mobile_number=mobile,
        password_hash=hash_password(payload.password, db),
        full_name=payload.full_name.strip(),
        role_id=role.id,
        is_active=True,
        otp_verified=True,
        otp_expires_at=None,
    )
    db.add(user)
    db.flush()
    spice = ["No spice", "Mild", "Medium", "Spicy", "Extra spicy"][payload.spice_level]
    diet = ", ".join(part for part in [payload.dietary_preferences.strip(), f"Spice: {spice}"] if part)
    communication = f"Alternate phone: {payload.alternate_phone.strip()}" if payload.alternate_phone.strip() else ""
    profile = CustomerProfile(
        user_id=user.id,
        dietary_preferences=diet,
        allergy_notes=payload.allergy_notes.strip(),
        communication_preferences=communication,
        order_email_notifications=payload.order_email_notifications,
    )
    db.add(profile)
    db.flush()
    db.add(
        CustomerAddress(
            user_id=user.id,
            profile_id=profile.id,
            label=payload.address_label.strip() or "Home",
            house_flat=payload.house_flat.strip(),
            street=payload.street.strip(),
            area=payload.area.strip(),
            city=payload.city.strip(),
            pin_code=payload.pin_code.strip(),
            landmark=payload.landmark.strip(),
            delivery_instructions=payload.delivery_instructions.strip(),
            is_default=True,
        )
    )
    AuditService.write_log(
        db, action="signup", entity_type="user", entity_id=user.id, actor_user_id=user.id,
        details={"username": user.username, "flow": "email_otp"},
    )
    db.commit()
    db.refresh(user)
    return _issue_session(user, response, db)
