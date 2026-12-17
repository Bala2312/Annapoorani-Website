from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import CLOUDFLARE_WORKERS
from app.core.security import require_permission
from app.db.session import get_db
from app.models.inventory import MarketPrice
from app.services.ai_learning_service import AIService

router = APIRouter()


class MarketPriceRequest(BaseModel):
    ingredient_id: int
    price: float
    recorded_on: str | None = None
    market: str | None = None
    source: str | None = None
    status: str = "available"


@router.get("/health")
def ai_health(db: Session = Depends(get_db), _: object = Depends(require_permission("ai"))):
    return AIService.get_model_health(db)


@router.get("/benchmark")
def ai_benchmark(db: Session = Depends(get_db), model_names: str | None = Query(default=None), _: object = Depends(require_permission("ai"))):
    names = model_names.split(",") if model_names else None
    if names:
        names = [item.strip() for item in names if item.strip()]
    return AIService.benchmark_models(db, names)


@router.get("/observations")
def ai_observations(db: Session = Depends(get_db), model_name: str | None = Query(default=None), _: object = Depends(require_permission("ai"))):
    return AIService.list_observations(db, model_name=model_name)


@router.get("/market-prices")
def list_market_prices(db: Session = Depends(get_db), _: object = Depends(require_permission("market"))):
    rows = db.query(MarketPrice).order_by(MarketPrice.recorded_on.desc()).all()
    return {
        "status": "ok" if rows else "unavailable",
        "available": bool(rows),
        "items": [
            {
                "id": row.id,
                "ingredient_id": row.ingredient_id,
                "price": float(row.price),
                "recorded_on": row.recorded_on.isoformat() if row.recorded_on else None,
                "market": getattr(row, "market", "") or "",
                "source": getattr(row, "source", "") or "",
                "status": getattr(row, "status", "available") or "available",
            }
            for row in rows
        ],
        "message": "Market pricing is informational only and is not substituted for actual purchase cost data." if rows else "Market data is unavailable for the current dataset.",
    }


@router.post("/market-price")
def record_market_price(payload: MarketPriceRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("market"))):
    try:
        return AIService.record_market_price(
            db,
            payload.ingredient_id,
            payload.price,
            payload.recorded_on,
            market=payload.market,
            source=payload.source,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/forecast")
def ai_forecast(db: Session = Depends(get_db), ingredient_id: int | None = Query(default=None), model_name: str = "demand_forecast", _: object = Depends(require_permission("ai"))):
    return AIService.create_forecast(db, ingredient_id=ingredient_id, model_name=model_name)


@router.post("/train")
def train_models(db: Session = Depends(get_db), _: object = Depends(require_permission("ai"))):
    """Authorized, explicit training action; it never fabricates observations."""
    if CLOUDFLARE_WORKERS:
        raise HTTPException(
            status_code=501,
            detail="Model training is unavailable on Cloudflare Workers Free. Forecasting continues with the deterministic baseline and recorded history.",
        )
    from app.ml.training import train_correction_champion

    return train_correction_champion(db)
