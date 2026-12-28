import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.engine import make_url

CLOUDFLARE_WORKERS = os.getenv("CLOUDFLARE_WORKERS", "").strip().lower() == "true"
# On Cloudflare the app is imported at deploy time to build the Worker's memory
# snapshot, before secrets exist. Secret checks then run on the first request
# (see backend/cloudflare_worker.py), after the secrets are injected.
WORKER_SNAPSHOT = CLOUDFLARE_WORKERS and os.getenv("WORKER_SNAPSHOT", "") == "1"
if not CLOUDFLARE_WORKERS:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[3] / ".env")

APP_NAME = os.getenv("APP_NAME", "Cloud Kitchen Inventory & AI Management System")
APP_ENV = os.getenv("APP_ENV", "development")
DEPLOYMENT_ENV = os.getenv("DEPLOYMENT_ENV", APP_ENV).strip().lower()
_VALID_ENVS = {"development", "test", "staging", "production"}
if APP_ENV not in _VALID_ENVS:
    raise RuntimeError(f"APP_ENV must be one of: {', '.join(sorted(_VALID_ENVS))}.")
if DEPLOYMENT_ENV not in _VALID_ENVS:
    raise RuntimeError(f"DEPLOYMENT_ENV must be one of: {', '.join(sorted(_VALID_ENVS))}.")
if (APP_ENV in {"staging", "production"} or DEPLOYMENT_ENV in {"staging", "production"}) and APP_ENV != DEPLOYMENT_ENV:
    raise RuntimeError("APP_ENV and DEPLOYMENT_ENV must match in staging and production.")

if CLOUDFLARE_WORKERS:
    DATABASE_URL = ""
elif APP_ENV == "test" and not os.getenv("DATABASE_URL"):
    DATABASE_URL = "sqlite:///./cloud_kitchen_test.db"
else:
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "sqlite:///./cloud_kitchen_dev.db" if APP_ENV == "development" else "",
    )
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]
def validate_test_startup(app_env: str, deployment_env: str, database_url: str, reset_enabled: bool) -> None:
    if app_env != "test":
        return
    if deployment_env in {"staging", "production"}:
        raise RuntimeError("APP_ENV=test is prohibited in a staging or production deployment.")
    database = make_url(database_url).database
    if make_url(database_url).get_backend_name() != "sqlite":
        raise RuntimeError("APP_ENV=test may only use an isolated SQLite database.")
    if database not in {None, ":memory:"} and not Path(database).name.lower().endswith(("_test.db", "_test.sqlite3")):
        raise RuntimeError("Test-mode SQLite files must have a *_test.db or *_test.sqlite3 name.")
    if not reset_enabled:
        raise RuntimeError("APP_ENV=test requires ALLOW_TEST_DATABASE_RESET=true.")


validate_test_startup(
    APP_ENV,
    DEPLOYMENT_ENV,
    DATABASE_URL,
    os.getenv("ALLOW_TEST_DATABASE_RESET", "").strip().lower() == "true",
)

SECRET_KEY = os.getenv("SECRET_KEY", "")
MFA_ENCRYPTION_KEY = os.getenv("MFA_ENCRYPTION_KEY", "")
ALGORITHM = os.getenv("ALGORITHM", os.getenv("JWT_ALGORITHM", "HS256"))
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15" if APP_ENV in {"production", "staging"} else "60"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "cloud_kitchen")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
CORS_ALLOW_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
PUBLIC_APP_URL = os.getenv(
    "PUBLIC_APP_URL",
    CORS_ALLOW_ORIGINS[0] if CORS_ALLOW_ORIGINS else "http://localhost:8000",
).strip().rstrip("/")
_public_app = urlsplit(PUBLIC_APP_URL)
if (
    _public_app.scheme not in {"http", "https"}
    or not _public_app.hostname
    or _public_app.path
    or _public_app.query
    or _public_app.fragment
    or _public_app.username
    or _public_app.password
):
    raise RuntimeError("PUBLIC_APP_URL must be an HTTP(S) origin without a path, query, or credentials.")
if APP_ENV in {"staging", "production"} and (
    _public_app.scheme != "https" or PUBLIC_APP_URL not in CORS_ALLOW_ORIGINS
):
    raise RuntimeError("Deployable PUBLIC_APP_URL must be HTTPS and included in CORS_ALLOW_ORIGINS.")
if APP_ENV in {"staging", "production"} and not WORKER_SNAPSHOT and (
    len(MFA_ENCRYPTION_KEY) < 32 or MFA_ENCRYPTION_KEY == SECRET_KEY
):
    raise RuntimeError("MFA_ENCRYPTION_KEY must be a separate private value of at least 32 characters.")
CUSTOMER_PASSWORD_RESET_TTL_MINUTES = int(os.getenv("CUSTOMER_PASSWORD_RESET_TTL_MINUTES", "30"))
if CUSTOMER_PASSWORD_RESET_TTL_MINUTES < 5 or CUSTOMER_PASSWORD_RESET_TTL_MINUTES > 120:
    raise RuntimeError("CUSTOMER_PASSWORD_RESET_TTL_MINUTES must be between 5 and 120.")
# Off by default (owner's decision, Dec 2026): a correct username and password
# signs staff and admins straight in. Set ADMIN_MFA_REQUIRED=true to bring back
# the authenticator step for administrators.
_admin_mfa_required = os.getenv("ADMIN_MFA_REQUIRED", "false").strip().lower()
if _admin_mfa_required not in {"true", "false"}:
    raise RuntimeError("ADMIN_MFA_REQUIRED must be either true or false.")
ADMIN_MFA_REQUIRED = _admin_mfa_required == "true"
CSP_CONNECT_SRC = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CSP_CONNECT_SRC", ",".join(CORS_ALLOW_ORIGINS)).split(",")
    if origin.strip()
]
if "*" in CSP_CONNECT_SRC:
    raise RuntimeError("CSP_CONNECT_SRC must use explicit origins; wildcards are not permitted.")
for origin in CSP_CONNECT_SRC:
    parsed_origin = urlsplit(origin)
    if (
        parsed_origin.scheme not in {"http", "https"}
        or not parsed_origin.netloc
        or not parsed_origin.hostname
        or parsed_origin.path
        or parsed_origin.query
        or parsed_origin.fragment
        or parsed_origin.username
        or parsed_origin.password
        or any(character in origin for character in " ;'\"\r\n\t")
    ):
        raise RuntimeError("CSP_CONNECT_SRC entries must be explicit HTTP(S) origins without paths or credentials.")
    try:
        parsed_origin.port
    except ValueError as exc:
        raise RuntimeError("CSP_CONNECT_SRC contains an invalid port.") from exc

SMS_PROVIDER = os.getenv("SMS_PROVIDER", "mock" if APP_ENV == "test" else "").strip().lower()
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "").strip()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").strip().lower() == "true"
# Sender shown on customer emails. On Cloudflare the "annapoorani-mailer" Worker
# (mailer/) does the actual Gmail SMTP send; its app password is a Worker secret.
EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip() or SMTP_FROM
EMAIL_FROM_NAME = os.getenv("EMAIL_FROM_NAME", "Sri Annapoorani Veg Delight").strip()
SMTP_CONFIGURED = bool(SMTP_HOST and SMTP_USERNAME and SMTP_PASSWORD and SMTP_FROM)
SMS_CONFIGURED = SMS_PROVIDER == "twilio" and all(
    (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER)
)
DEVELOPMENT_OTP_EXPOSE = os.getenv("DEVELOPMENT_OTP_EXPOSE", "false").lower() == "true"
ALLOW_STAFF_REGISTRATION = os.getenv(
    "ALLOW_STAFF_REGISTRATION",
    "true" if APP_ENV in {"development", "test"} else "false",
).strip().lower() == "true"
ROLE_PERMISSIONS_JSON = os.getenv("ROLE_PERMISSIONS_JSON", "").strip()

BUSINESS_TIMEZONE = os.getenv("BUSINESS_TIMEZONE", "Asia/Kolkata").strip()
SERVICE_DAY_CUTOFF = os.getenv("SERVICE_DAY_CUTOFF", "00:00").strip()
# Shown to customers on the site and on bills. Admin Settings or these env vars override them.
BUSINESS_PHONE = os.getenv("BUSINESS_PHONE", "").strip() or "+91 82488 65750"
BUSINESS_EMAIL = os.getenv("BUSINESS_EMAIL", "").strip()
BUSINESS_ADDRESS = os.getenv("BUSINESS_ADDRESS", "").strip() or (
    "Plot No. 57, 4th Street, West Side, Athithanar Nagar, Ayyapanthangal, Chennai 600056"
)
# Registration certificate number; must be printed on every bill.
BUSINESS_FSSAI = os.getenv("BUSINESS_FSSAI", "").strip() or "22426072000588"
BUSINESS_GSTIN = os.getenv("BUSINESS_GSTIN", "").strip()
ADMIN_VERIFICATION_EMAIL = os.getenv(
    "ADMIN_VERIFICATION_EMAIL",
    "sriannapoorani.vegdelight@gmail.com",
).strip().lower()
ADMIN_VERIFICATION_PHONE = os.getenv(
    "ADMIN_VERIFICATION_PHONE",
    "+916369899411",
).strip()
ORDER_CONFIRMATION_MODE = os.getenv("ORDER_CONFIRMATION_MODE", "unconfigured").strip().lower()
PAYMENT_MODE = os.getenv("PAYMENT_MODE", "unconfigured").strip().lower()
# Razorpay (online payment at checkout). On Cloudflare these are Worker secrets,
# injected per isolate, so read them through razorpay_configured()/the module.
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
# WhatsApp ordering bot (Meta WhatsApp Cloud API). Secrets on Cloudflare,
# injected per isolate, so read them through whatsapp_configured()/the module.
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "").strip()
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
WHATSAPP_GRAPH_VERSION = os.getenv("WHATSAPP_GRAPH_VERSION", "v23.0").strip()
# Approved marketing template for "we're live again" (paid per message, optional).
WHATSAPP_LIVE_TEMPLATE = os.getenv("WHATSAPP_LIVE_TEMPLATE", "").strip()
WHATSAPP_TEMPLATE_LANGUAGE = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en").strip()


def whatsapp_configured() -> bool:
    import sys

    module = sys.modules[__name__]
    return bool(
        module.WHATSAPP_ACCESS_TOKEN
        and module.WHATSAPP_PHONE_NUMBER_ID
        and module.WHATSAPP_APP_SECRET
        and module.WHATSAPP_VERIFY_TOKEN
    )


def razorpay_configured() -> bool:
    import sys

    module = sys.modules[__name__]
    return bool(module.RAZORPAY_KEY_ID and module.RAZORPAY_KEY_SECRET)
MARKET_PRICE_SOURCE = os.getenv("MARKET_PRICE_SOURCE", "").strip()
MANDI_API_BASE_URL = os.getenv("MANDI_API_BASE_URL", "https://api.dharun.dev/v1/mandi").strip().rstrip("/")
MANDI_REFRESH_TIME = os.getenv("MANDI_REFRESH_TIME", "11:00").strip()
DATA_GOV_IN_API_KEY = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
DATA_GOV_IN_RESOURCE_ID = os.getenv("DATA_GOV_IN_RESOURCE_ID", "").strip()
if bool(DATA_GOV_IN_API_KEY) != bool(DATA_GOV_IN_RESOURCE_ID):
    raise RuntimeError("Configure both DATA_GOV_IN_API_KEY and DATA_GOV_IN_RESOURCE_ID to enable the government fallback.")
if DATA_GOV_IN_RESOURCE_ID and not re.fullmatch(r"[A-Za-z0-9_-]+", DATA_GOV_IN_RESOURCE_ID):
    raise RuntimeError("DATA_GOV_IN_RESOURCE_ID contains unsupported characters.")
if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", MANDI_REFRESH_TIME):
    raise RuntimeError("MANDI_REFRESH_TIME must use 24-hour HH:MM format.")
BUSINESS_CURRENCY = os.getenv("BUSINESS_CURRENCY", "").strip().upper()
MONITORING_DSN = os.getenv("MONITORING_DSN", "").strip()
MONITORING_WEBHOOK_URL = os.getenv("MONITORING_WEBHOOK_URL", "").strip()
MONITORING_WEBHOOK_TOKEN = os.getenv("MONITORING_WEBHOOK_TOKEN", "").strip()
if MONITORING_WEBHOOK_URL:
    monitoring_webhook = urlsplit(MONITORING_WEBHOOK_URL)
    if (
        monitoring_webhook.scheme != "https"
        or not monitoring_webhook.hostname
        or monitoring_webhook.username
        or monitoring_webhook.password
        or monitoring_webhook.fragment
    ):
        raise RuntimeError("MONITORING_WEBHOOK_URL must be an HTTPS URL without embedded credentials or fragments.")
EXPENSE_CATEGORIES = [
    category.strip()
    for category in os.getenv("EXPENSE_CATEGORIES", "").split(",")
    if category.strip()
]

try:
    ZoneInfo(BUSINESS_TIMEZONE)
except ZoneInfoNotFoundError as exc:
    raise RuntimeError("BUSINESS_TIMEZONE must name a valid IANA timezone.") from exc

try:
    _cutoff_hour, _cutoff_minute = (int(value) for value in SERVICE_DAY_CUTOFF.split(":"))
    if not (0 <= _cutoff_hour <= 23 and 0 <= _cutoff_minute <= 59):
        raise ValueError
except ValueError as exc:
    raise RuntimeError("SERVICE_DAY_CUTOFF must use HH:MM in 24-hour time.") from exc

_policies_raw = os.getenv("OPERATIONAL_POLICIES_JSON", "").strip()
try:
    OPERATIONAL_POLICIES = json.loads(_policies_raw) if _policies_raw else {}
except json.JSONDecodeError as exc:
    raise RuntimeError("OPERATIONAL_POLICIES_JSON must contain valid JSON.") from exc
if not isinstance(OPERATIONAL_POLICIES, dict):
    raise RuntimeError("OPERATIONAL_POLICIES_JSON must be a JSON object.")

PUBLIC_ORDER_RATE_LIMIT = int(os.getenv("PUBLIC_ORDER_RATE_LIMIT", "30"))
PUBLIC_ORDER_RATE_WINDOW_SECONDS = int(os.getenv("PUBLIC_ORDER_RATE_WINDOW_SECONDS", "60"))
if PUBLIC_ORDER_RATE_LIMIT < 1 or PUBLIC_ORDER_RATE_WINDOW_SECONDS < 1:
    raise RuntimeError("Public-order rate-limit values must be positive integers.")
AUTH_RATE_LIMIT = int(os.getenv("AUTH_RATE_LIMIT", "5"))
OTP_RATE_LIMIT = int(os.getenv("OTP_RATE_LIMIT", "3"))
AUTH_RATE_WINDOW_SECONDS = int(os.getenv("AUTH_RATE_WINDOW_SECONDS", "300"))
if min(AUTH_RATE_LIMIT, OTP_RATE_LIMIT, AUTH_RATE_WINDOW_SECONDS) < 1:
    raise RuntimeError("Authentication rate-limit values must be positive integers.")
RATE_LIMIT_BACKEND = os.getenv(
    "RATE_LIMIT_BACKEND",
    "memory" if APP_ENV in {"development", "test"} else "redis",
).strip().lower()
REDIS_URL = os.getenv("REDIS_URL", "").strip()
if RATE_LIMIT_BACKEND not in {"memory", "redis", "postgres"}:
    raise RuntimeError("RATE_LIMIT_BACKEND must be memory, redis, or postgres.")
if RATE_LIMIT_BACKEND == "redis" and urlsplit(REDIS_URL).scheme not in {"redis", "rediss"}:
    raise RuntimeError("REDIS_URL must use the redis:// or rediss:// scheme when Redis rate limiting is enabled.")
DATABASE_BACKUP_DIR = os.getenv("DATABASE_BACKUP_DIR", "").strip()
_backup_retention = os.getenv("DATABASE_BACKUP_RETENTION_DAYS", "").strip()
try:
    DATABASE_BACKUP_RETENTION_DAYS = int(_backup_retention) if _backup_retention else None
except ValueError as exc:
    raise RuntimeError("DATABASE_BACKUP_RETENTION_DAYS must be a positive integer.") from exc
if DATABASE_BACKUP_RETENTION_DAYS is not None and DATABASE_BACKUP_RETENTION_DAYS < 1:
    raise RuntimeError("DATABASE_BACKUP_RETENTION_DAYS must be a positive integer.")
PUBLIC_ORDERING_ENABLED = os.getenv(
    "PUBLIC_ORDERING_ENABLED",
    "true" if APP_ENV in {"development", "test"} else "false",
).strip().lower() == "true"


def public_ordering_is_enabled(settings: dict | None = None) -> bool:
    if not PUBLIC_ORDERING_ENABLED:
        return False
    operational = settings or {}
    default_setting = APP_ENV not in {"staging", "production"}
    if not isinstance(operational, dict) or not operational.get("public_ordering_enabled", default_setting):
        return False
    if APP_ENV in {"staging", "production"}:
        payment_mode = operational.get("payment_mode", PAYMENT_MODE)
        payment_ready = payment_mode == "manual" or (payment_mode == "online" and razorpay_configured())
        return payment_ready and operational.get("order_confirmation_mode", ORDER_CONFIRMATION_MODE) == "manual"
    return True

if ORDER_CONFIRMATION_MODE not in {"unconfigured", "manual", "automatic"}:
    raise RuntimeError("ORDER_CONFIRMATION_MODE must be unconfigured, manual, or automatic.")
if PAYMENT_MODE not in {"unconfigured", "manual", "online"}:
    raise RuntimeError("PAYMENT_MODE must be unconfigured, manual, or online.")

# Where admin uploads (dish photos, policy PDFs) are kept:
#   local    - files under frontend/assets (local development only)
#   database - bytes in the stored_files table (default on Cloudflare; no R2 needed)
#   r2       - a Cloudflare R2 bucket bound as UPLOADS
UPLOAD_STORAGE = os.getenv(
    "UPLOAD_STORAGE", "database" if CLOUDFLARE_WORKERS else "local"
).strip().lower()
if UPLOAD_STORAGE not in {"local", "database", "r2"}:
    raise RuntimeError("UPLOAD_STORAGE must be local, database, or r2.")
if UPLOAD_STORAGE == "r2" and not CLOUDFLARE_WORKERS:
    raise RuntimeError("UPLOAD_STORAGE=r2 is only available on Cloudflare Workers.")
if UPLOAD_STORAGE == "local" and CLOUDFLARE_WORKERS:
    raise RuntimeError("Cloudflare Workers cannot write local files; use UPLOAD_STORAGE=database or r2.")

def validate_runtime_configuration() -> None:
    """Fail closed for deployable environments; development remains explicit."""
    if APP_ENV in {"production", "staging"}:
        if DEPLOYMENT_ENV == "test":
            raise RuntimeError("A staging or production build cannot run with DEPLOYMENT_ENV=test.")
        if not SECRET_KEY or SECRET_KEY == "change-me-in-production" or len(SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be a unique value of at least 32 characters outside development.")
        if len(MFA_ENCRYPTION_KEY) < 32 or MFA_ENCRYPTION_KEY == SECRET_KEY:
            raise RuntimeError("MFA_ENCRYPTION_KEY must be a separate private value of at least 32 characters.")
        if not CLOUDFLARE_WORKERS and (
            not DATABASE_URL or make_url(DATABASE_URL).get_backend_name() != "postgresql"
        ):
            raise RuntimeError("A PostgreSQL DATABASE_URL is required outside development.")
        if DATABASE_URL:
            parsed_database_url = make_url(DATABASE_URL)
            if parsed_database_url.username == "postgres" and parsed_database_url.password == "postgres":
                raise RuntimeError("Default PostgreSQL credentials are not permitted outside development.")
        if not CORS_ALLOW_ORIGINS or "*" in CORS_ALLOW_ORIGINS:
            raise RuntimeError("Production CORS_ALLOW_ORIGINS must contain explicit website origins.")
        if any("localhost" in origin or "127.0.0.1" in origin for origin in CORS_ALLOW_ORIGINS):
            raise RuntimeError("Localhost CORS origins are not permitted outside development.")
        if ACCESS_TOKEN_EXPIRE_MINUTES < 1 or ACCESS_TOKEN_EXPIRE_MINUTES > 60:
            raise RuntimeError("ACCESS_TOKEN_EXPIRE_MINUTES must be between 1 and 60 outside development.")
        if SMS_PROVIDER == "twilio" and not all((TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER)):
            raise RuntimeError("Twilio SMS requires an account SID, auth token, and sender number.")
        if SMS_PROVIDER == "mock" or DEVELOPMENT_OTP_EXPOSE:
            raise RuntimeError("Mock SMS and development OTP disclosure are prohibited outside development.")
        if RATE_LIMIT_BACKEND != "redis" and not (
            CLOUDFLARE_WORKERS and RATE_LIMIT_BACKEND == "postgres"
        ):
            raise RuntimeError(
                "Deployable environments require Redis-backed distributed rate limiting, "
                "except Cloudflare Workers may use the PostgreSQL backend."
            )
        if RATE_LIMIT_BACKEND == "redis" and urlsplit(REDIS_URL).scheme != "rediss":
            raise RuntimeError("Deployable environments require a TLS-protected rediss:// URL for Redis.")


if APP_ENV in {"production", "staging"} and not WORKER_SNAPSHOT:
    validate_runtime_configuration()
