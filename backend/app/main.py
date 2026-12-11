import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import perf_counter
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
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
from app.core.config import APP_ENV, CORS_ALLOW_ORIGINS, DATABASE_URL
from app.core.config import MONITORING_WEBHOOK_TOKEN, MONITORING_WEBHOOK_URL
from app.ops.monitoring import WebhookMonitoringProvider, install_monitoring_provider, report_exception, report_message
from app.db.base import Base
from app.db.database import engine

logger = logging.getLogger("app.request")
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

def initialize_database() -> None:
    if APP_ENV == "test":
        if not DATABASE_URL.startswith("sqlite"):
            raise RuntimeError("Test startup may only reset an isolated SQLite database.")
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
    elif APP_ENV == "development" and DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    if MONITORING_WEBHOOK_URL:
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
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_request_failures(request: Request, call_next):
    started_at = perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        report_exception(exc, {"method": request.method, "path": request.url.path})
        raise
    if response.status_code >= 500:
        report_message("HTTP request returned a server error.", {"method": request.method, "path": request.url.path, "status": str(response.status_code), "duration_ms": f"{(perf_counter() - started_at) * 1000:.1f}"})
    return response

app.include_router(ai_router, prefix="/api/ai", tags=["ai"])
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(dashboard_router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(inventory_router, prefix="/api/inventory", tags=["inventory"])
app.include_router(sop_router, prefix="/api/sop", tags=["sop"])
app.include_router(menu_router, prefix="/api/menu", tags=["menu"])
app.include_router(orders_router, prefix="/api/orders", tags=["orders"])
app.include_router(production_router, prefix="/api/production", tags=["production"])
app.include_router(chef_log_router, prefix="/api/chef-log", tags=["chef_log"])
app.include_router(reconciliation_router, prefix="/api/reconciliation", tags=["reconciliation"])
app.include_router(reports_router, prefix="/api/reports", tags=["reports"])
app.include_router(notifications_router, prefix="/api/notifications", tags=["notifications"])
app.include_router(stock_master_router, prefix="/api/stock-master", tags=["stock_master"])
app.include_router(settings_router, prefix="/api/settings", tags=["settings"])


def _database_status() -> str:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "connected"
    except SQLAlchemyError as exc:
        logger.warning("Database readiness probe failed error_type=%s", type(exc).__name__)
        return "unavailable"


def _readiness_payload(response: Response) -> dict:
    database = _database_status()
    if database != "connected":
        response.status_code = 503
    return {
        "status": "ok" if database == "connected" else "unavailable",
        "service": "cloud-kitchen-api",
        "version": "0.1.0",
        "database": database,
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


reference_root = Path(__file__).resolve().parents[2] / "FRONTEND-REFERENCE-SCREEENSHOTS"
if reference_root.exists():
    app.mount("/FRONTEND-REFERENCE-SCREEENSHOTS", StaticFiles(directory=str(reference_root)), name="reference_assets")

frontend_root = Path(__file__).resolve().parents[2] / "frontend"
if frontend_root.exists():
    app.mount("/", StaticFiles(directory=str(frontend_root), html=True), name="frontend")
