from datetime import date
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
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
from app.core.config import APP_ENV, CORS_ALLOW_ORIGINS
from app.db.base import Base
from app.db.database import engine
from app.db.session import SessionLocal
from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.menu import DailyMenu, DailyMenuItem

app = FastAPI(
    title="Cloud Kitchen Inventory & AI Management System",
    version="0.1.0",
    description="Python-first backend for daily kitchen operations, inventory, and AI forecasting.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def initialize_database() -> None:
    if APP_ENV == "test":
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)


def seed_reference_data() -> None:
    db = SessionLocal()
    try:
        if db.query(Ingredient).count() == 0:
            db.add_all(
                [
                    Ingredient(
                        code="TOMATO",
                        name="Tomato",
                        unit="kg",
                        category="vegetable",
                        current_stock=25.0,
                        reorder_threshold=8.0,
                    ),
                    Ingredient(
                        code="ONION",
                        name="Onion",
                        unit="kg",
                        category="vegetable",
                        current_stock=20.0,
                        reorder_threshold=6.0,
                    ),
                    Ingredient(
                        code="CHICKEN",
                        name="Chicken",
                        unit="kg",
                        category="protein",
                        current_stock=18.0,
                        reorder_threshold=5.0,
                    ),
                ]
            )

        if db.query(Dish).count() == 0:
            biryani = Dish(code="CHICKEN_BIRYANI", name="Chicken Biryani", description="Signature biryani")
            gravy = Dish(code="CURRY_GRAVY", name="Paneer Curry", description="Chef special curry")
            db.add_all([biryani, gravy])
            db.flush()

            today = date.today()
            existing_menu = db.query(DailyMenu).filter(DailyMenu.service_date == today, DailyMenu.meal_service == "lunch").first()
            if existing_menu is None:
                menu = DailyMenu(service_date=today, meal_service="lunch", status="published")
                db.add(menu)
                db.flush()
                db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=biryani.id, display_order=1))
                db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=gravy.id, display_order=2))

        db.commit()
    finally:
        db.close()


@app.on_event("startup")
def startup_event():
    initialize_database()
    seed_reference_data()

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


def _database_status() -> str:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "connected"
    except Exception:
        return "unavailable"


@app.get("/health")
def root_health():
    return {
        "status": "ok",
        "service": "cloud-kitchen-api",
        "version": "0.1.0",
        "database": _database_status(),
    }


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "cloud-kitchen-api",
        "version": "0.1.0",
        "database": _database_status(),
    }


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
