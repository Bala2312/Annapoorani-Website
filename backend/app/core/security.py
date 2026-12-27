import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import ACCESS_TOKEN_EXPIRE_MINUTES, ALGORITHM, APP_ENV, SECRET_KEY
from app.core.passwords import hash_secret, verify_secret
from app.core.permissions import require_permission as has_permission
from app.db.session import get_db
from app.models.user import User

security = HTTPBearer(auto_error=False)
SESSION_COOKIE_NAME = "annapoorani_session"
CSRF_COOKIE_NAME = "annapoorani_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
SESSION_COOKIE_SECURE = APP_ENV in {"staging", "production"}


def hash_password(password: str, db: Session | None = None) -> str:
    return hash_secret(password, db)


def verify_password(password: str, password_hash: str, db: Session | None = None) -> bool:
    return verify_secret(password, password_hash, db)


def create_access_token(subject: str, expires_delta: int | None = None, token_version: int = 0) -> str:
    ttl_minutes = expires_delta if expires_delta is not None else ACCESS_TOKEN_EXPIRE_MINUTES
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
    payload = {"sub": subject, "exp": expires_at, "ver": token_version}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_scoped_token(subject: str, purpose: str, expires_delta: int = 300) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_delta)
    return jwt.encode(
        {
            "sub": subject,
            "purpose": purpose,
            "jti": secrets.token_urlsafe(16),
            "exp": expires_at,
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def decode_scoped_token(token: str, purpose: str) -> str | None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    if payload.get("purpose") != purpose or not isinstance(subject, str) or not subject:
        return None
    return subject


def create_csrf_token() -> str:
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(SECRET_KEY.encode("utf-8"), nonce.encode("utf-8"), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return f"{nonce}.{encoded_signature}"


def verify_csrf_token(token: str) -> bool:
    try:
        nonce, encoded_signature = token.rsplit(".", 1)
        signature = base64.urlsafe_b64decode(encoded_signature + "=" * (-len(encoded_signature) % 4))
    except (ValueError, TypeError):
        return False
    expected = hmac.new(SECRET_KEY.encode("utf-8"), nonce.encode("utf-8"), hashlib.sha256).digest()
    return hmac.compare_digest(signature, expected)


# Plain functions on purpose: they query the database, and doing that in an
# async dependency blocks the event loop (the whole site) when the pool is busy.
def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
):
    token = credentials.credentials if credentials and credentials.credentials else request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing credentials",
        )
    return _get_user_from_token(token, db)


def get_optional_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User | None:
    token = credentials.credentials if credentials and credentials.credentials else request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    return _get_user_from_token(token, db)


def _get_user_from_token(token: str, db: Session) -> User:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from exc

    username = payload.get("sub")
    if not username or "purpose" in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        )

    user = db.query(User).filter(User.username == username).first()
    token_version = payload.get("ver", 0)
    if not user or not user.is_active or token_version != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


def require_permission(permission: str):
    def dependency(current_user: User = Depends(get_current_user)):
        role_name = current_user.role.name if current_user.role else "staff"
        if not has_permission(role_name, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission '{permission}' required",
            )
        return current_user

    return dependency
