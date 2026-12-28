import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import perf_counter
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from alembic.script import ScriptDirectory
from alembic.runtime.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.payments import router as payments_router
from app.api.dashboard import router as dashboard_router
from app.api.inventory import router as inventory_router
from app.api.sop import router as sop_router
from app.api.menu import router as menu_router
from app.api.orders import router as orders_router
from app.api.production import router as production_router
from app.api.chef_log import router as chef_log_router
from app.api.reconciliation import router as reconciliation_router
from app.api.reports import router as reports_router
from app.api.notifications import router as notifications_router
from app.api.stock_master import router as stock_master_router
from app.api.settings import router as settings_router
from app.api.contact import router as contact_router
from app.api.policies import router as policies_router
from app.api.customer import router as customer_router
from app.api.support import router as support_router
from app.api.whatsapp import router as whatsapp_router
from app.core.config import (
    APP_ENV,
    CLOUDFLARE_WORKERS,
    CORS_ALLOW_ORIGINS,
    CSP_CONNECT_SRC,
    DATABASE_URL,
    DEPLOYMENT_ENV,
    MONITORING_WEBHOOK_TOKEN,
    MONITORING_WEBHOOK_URL,
)
from app.core.rate_limit import rate_limit_backend_status
from app.ops.monitoring import WebhookMonitoringProvider, install_monitoring_provider, report_exception, report_message
from app.core.security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    verify_csrf_token,
)
from app.db.base import Base
from app.db.database import engine, get_engine

logger = logging.getLogger("app.request")
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

def initialize_database() -> None:
    if CLOUDFLARE_WORKERS:
        return
    if APP_ENV == "test":
        if not DATABASE_URL.startswith("sqlite"):
            raise RuntimeError("Test startup may only reset an isolated SQLite database.")
        Base.metadata.drop_all(bind=get_engine())
        Base.metadata.create_all(bind=get_engine())
    elif APP_ENV == "development" and DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(bind=get_engine())


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    if MONITORING_WEBHOOK_URL and not CLOUDFLARE_WORKERS:
        install_monitoring_provider(
            WebhookMonitoringProvider(MONITORING_WEBHOOK_URL, MONITORING_WEBHOOK_TOKEN)
        )
    initialize_database()
    yield


app = FastAPI(
    title="Cloud Kitchen Inventory & AI Management System",
    version="0.1.0",
    description="Python-first backend for daily kitchen operations, inventory, and AI forecasting.",
    lifespan=lifespan,
    # Interactive API docs expose every route and schema; keep them off in
    # deployable environments.
    docs_url=None if DEPLOYMENT_ENV in {"staging", "production"} else "/docs",
    redoc_url=None if DEPLOYMENT_ENV in {"staging", "production"} else "/redoc",
    openapi_url=None if DEPLOYMENT_ENV in {"staging", "production"} else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Razorpay Standard Checkout runs only on the checkout page (frontend/_headers
# has the same rule for Cloudflare).
_CHECKOUT_PATHS = {"/checkout.html", "/checkout"}
_RAZORPAY_SCRIPT = "https://checkout.razorpay.com"
_RAZORPAY_FRAMES = "https://api.razorpay.com https://checkout.razorpay.com"
_RAZORPAY_CONNECT = "https://api.razorpay.com https://lumberjack.razorpay.com"


def _apply_security_headers(response: Response, request_id: str = "", path: str = "") -> None:
    checkout = path in _CHECKOUT_PATHS
    connect_sources = " ".join(["'self'", *CSP_CONNECT_SRC, *([_RAZORPAY_CONNECT] if checkout else [])])
    directives = [
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "script-src 'self' https://cdn.jsdelivr.net" + (f" {_RAZORPAY_SCRIPT}" if checkout else ""),
        "script-src-attr 'none'",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: https:",
        f"connect-src {connect_sources}",
    ]
    if checkout:
        directives.append(f"frame-src {_RAZORPAY_FRAMES}")
    if DEPLOYMENT_ENV in {"staging", "production"}:
        directives.append("upgrade-insecure-requests")
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Content-Security-Policy"] = "; ".join(directives)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # Razorpay opens bank/UPI windows that report back to the checkout page.
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups" if checkout else "same-origin"
    if request_id:
        response.headers["X-Request-ID"] = request_id


@app.exception_handler(Exception)
async def unhandled_exception_response(request: Request, _: Exception) -> JSONResponse:
    response = JSONResponse(status_code=500, content={"detail": "Internal server error."})
    _apply_security_headers(response, getattr(request.state, "request_id", ""))
    return response


@app.middleware("http")
async def log_request_failures(request: Request, call_next):
    started_at = perf_counter()
    request_id = uuid4().hex
    request.state.request_id = request_id
    request_context = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
    }
    response = None
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    has_bearer_auth = bool(request.headers.get("authorization", "").lower().startswith("bearer "))
    is_auth_bootstrap_endpoint = request.url.path.rstrip("/") in {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/send-otp",
        "/api/auth/verify-otp",
    }
    if (
        session_cookie
        and not has_bearer_auth
        and not is_auth_bootstrap_endpoint
        and request.method.upper() not in {"GET", "HEAD", "OPTIONS", "TRACE"}
    ):
        csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
        csrf_header = request.headers.get(CSRF_HEADER_NAME, "")
        if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header or not verify_csrf_token(csrf_cookie):
            response = JSONResponse(
                status_code=403,
                content={"detail": "CSRF token missing or invalid."},
            )
    if response is None:
        try:
            response = await call_next(request)
        except Exception as exc:
            report_exception(exc, request_context)
            raise

    _apply_security_headers(response, request_id, request.url.path)

    if response.status_code >= 500:
        report_message(
            "HTTP request returned a server error.",
            {
                **request_context,
                "status": str(response.status_code),
                "duration_ms": f"{(perf_counter() - started_at) * 1000:.1f}",
            },
        )
    return response

app.include_router(ai_router, prefix="/api/ai", tags=["ai"])
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(dashboard_router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(inventory_router, prefix="/api/inventory", tags=["inventory"])
app.include_router(sop_router, prefix="/api/sop", tags=["sop"])
app.include_router(menu_router, prefix="/api/menu", tags=["menu"])
app.include_router(orders_router, prefix="/api/orders", tags=["orders"])
app.include_router(payments_router, prefix="/api/payments", tags=["payments"])
app.include_router(whatsapp_router, prefix="/api/whatsapp", tags=["whatsapp"])
app.include_router(production_router, prefix="/api/production", tags=["production"])
app.include_router(chef_log_router, prefix="/api/chef-log", tags=["chef_log"])
app.include_router(reconciliation_router, prefix="/api/reconciliation", tags=["reconciliation"])
app.include_router(reports_router, prefix="/api/reports", tags=["reports"])
app.include_router(notifications_router, prefix="/api/notifications", tags=["notifications"])
app.include_router(stock_master_router, prefix="/api/stock-master", tags=["stock_master"])
app.include_router(settings_router, prefix="/api/settings", tags=["settings"])
app.include_router(contact_router, prefix="/api/contact", tags=["contact"])
app.include_router(policies_router, prefix="/api/policies", tags=["policies"])
app.include_router(customer_router, prefix="/api/customer", tags=["customer"])
app.include_router(support_router, prefix="/api/support", tags=["support"])


def _database_status() -> str:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return "connected"
    except SQLAlchemyError as exc:
        logger.warning("Database readiness probe failed error_type=%s", type(exc).__name__)
        return "unavailable"


def _migration_revision_status() -> tuple[str, str | None, str | None]:
    try:
        with get_engine().connect() as connection:
            current_revision = MigrationContext.configure(connection).get_current_revision()
        migrations_dir = Path(__file__).resolve().parents[1] / "alembic"
        head_revision = ScriptDirectory(str(migrations_dir)).get_current_head()
    except (SQLAlchemyError, CommandError, OSError) as exc:
        logger.warning("Migration readiness probe failed error_type=%s", type(exc).__name__)
        return "unavailable", None, None

    if current_revision == head_revision:
        return "current", current_revision, head_revision
    if DEPLOYMENT_ENV in {"staging", "production"}:
        return ("missing" if current_revision is None else "behind"), current_revision, head_revision
    return "not_required", current_revision, head_revision


def _readiness_payload(response: Response) -> dict:
    database = _database_status()
    migration_status, current_revision, head_revision = _migration_revision_status()
    rate_limit_backend, rate_limit_status = rate_limit_backend_status()
    if database != "connected" or (
        DEPLOYMENT_ENV in {"staging", "production"} and rate_limit_status != "connected"
    ) or (
        DEPLOYMENT_ENV in {"staging", "production"} and migration_status != "current"
    ):
        response.status_code = 503
    return {
        "status": (
            "ok"
            if database == "connected"
            and (DEPLOYMENT_ENV not in {"staging", "production"} or rate_limit_status == "connected")
            and (DEPLOYMENT_ENV not in {"staging", "production"} or migration_status == "current")
            else "unavailable"
        ),
        "service": "cloud-kitchen-api",
        "version": "0.1.0",
        "database": database,
        "rate_limit_backend": rate_limit_backend,
        "rate_limit_status": rate_limit_status,
        "migration_status": migration_status,
        "current_revision": current_revision,
        "head_revision": head_revision,
    }


@app.get("/health/live")
@app.get("/api/health/live")
def liveness_check():
    return {
        "status": "ok",
        "service": "cloud-kitchen-api",
        "version": "0.1.0",
    }


@app.get("/health/ready")
@app.get("/api/health/ready")
@app.get("/health")
@app.get("/api/health")
def readiness_check(response: Response):
    return _readiness_payload(response)


@app.get("/api")
def api_root():
    return {
        "message": "Cloud Kitchen API is running.",
        "endpoints": [
            "/api/health",
            "/api/dashboard",
            "/api/inventory",
            "/api/sop",
            "/api/orders",
            "/api/reports",
        ],
    }


@app.get("/favicon.ico", include_in_schema=False)
def legacy_favicon_request():
    return RedirectResponse("/favicon.svg", status_code=307)


reference_root = Path(__file__).resolve().parents[2] / "FRONTEND-REFERENCE-SCREEENSHOTS"
if reference_root.exists():
    app.mount("/FRONTEND-REFERENCE-SCREEENSHOTS", StaticFiles(directory=str(reference_root)), name="reference_assets")

frontend_root = Path(__file__).resolve().parents[2] / "frontend"
if frontend_root.exists():
    app.mount("/", StaticFiles(directory=str(frontend_root), html=True), name="frontend")
