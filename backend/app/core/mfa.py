import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet

from app.core.config import APP_NAME, MFA_ENCRYPTION_KEY, SECRET_KEY


def _fernet() -> Fernet:
    key_material = hmac.new(
        (MFA_ENCRYPTION_KEY or SECRET_KEY).encode("utf-8"),
        b"annapoorani-admin-mfa-encryption-v1",
        hashlib.sha256,
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def encrypt_totp_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_totp_secret(encrypted_secret: str) -> str:
    return _fernet().decrypt(encrypted_secret.encode("ascii")).decode("ascii")


def totp_uri(secret: str, account_name: str) -> str:
    label = quote(f"{APP_NAME}:{account_name}", safe="")
    issuer = quote(APP_NAME, safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


def verify_totp(secret: str, code: str, *, now: int | None = None) -> bool:
    return matching_totp_counter(secret, code, now=now) is not None


def matching_totp_counter(secret: str, code: str, *, now: int | None = None) -> int | None:
    if len(code) != 6 or not code.isdigit():
        return None
    try:
        key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    except (ValueError, TypeError):
        return None
    counter = (int(time.time()) if now is None else now) // 30
    for offset in (-1, 0, 1):
        matched_counter = counter + offset
        digest = hmac.new(key, struct.pack(">Q", matched_counter), hashlib.sha1).digest()
        index = digest[-1] & 0x0F
        value = struct.unpack(">I", digest[index:index + 4])[0] & 0x7FFFFFFF
        expected = f"{value % 1_000_000:06d}"
        if hmac.compare_digest(expected, code):
            return matched_counter
    return None
