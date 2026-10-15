import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

APP_NAME = os.getenv("APP_NAME", "Cloud Kitchen Inventory & AI Management System")
APP_ENV = os.getenv("APP_ENV", "development")

if APP_ENV == "test" and not os.getenv("DATABASE_URL"):
    DATABASE_URL = "sqlite:///./cloud_kitchen_test.db"
else:
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "sqlite:///./cloud_kitchen_dev.db" if APP_ENV == "development" else "",
    )

SECRET_KEY = os.getenv("SECRET_KEY", "")
ALGORITHM = os.getenv("ALGORITHM", os.getenv("JWT_ALGORITHM", "HS256"))
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "cloud_kitchen")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
CORS_ALLOW_ORIGINS = os.getenv(
    "CORS_ALLOW_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000",
).split(",")

SMS_PROVIDER = os.getenv("SMS_PROVIDER", "mock" if APP_ENV == "test" else "").strip().lower()
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "").strip()
DEVELOPMENT_OTP_EXPOSE = os.getenv("DEVELOPMENT_OTP_EXPOSE", "false").lower() == "true"


def validate_runtime_configuration() -> None:
    """Fail closed for deployable environments; development remains explicit."""
    if APP_ENV in {"production", "staging"}:
        if not SECRET_KEY or SECRET_KEY == "change-me-in-production" or len(SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be a unique value of at least 32 characters outside development.")
        if not DATABASE_URL or DATABASE_URL.startswith("sqlite"):
            raise RuntimeError("A PostgreSQL DATABASE_URL is required outside development.")
        if "postgres:postgres@" in DATABASE_URL:
            raise RuntimeError("Default PostgreSQL credentials are not permitted outside development.")


if APP_ENV not in {"development", "test"}:
    validate_runtime_configuration()
