from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.core.business_time import business_service_date
from app.db.session import get_db
from app.services.reporting_service import DailySummaryService, ForecastValidationService, WeeklyReportService
from app.models.daily_summary import DailySummary
from app.services.mandi_price_service import MandiPriceService

router = APIRouter()


@router.get("/market-prices")
def market_prices(
    report_date: str | None = Query(default=None),
    commodity: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("reports")),
):
    try:
        target_date = date.fromisoformat(report_date) if report_date else business_service_date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="report_date must be YYYY-MM-DD") from exc

    summary = MandiPriceService.commodity_summary(db, target_date)
    if commodity:
        effective_date, rows = MandiPriceService.prices_for_date(db, target_date, commodity)
        summary["selected_commodity"] = commodity
        summary["selected_reporting_date"] = effective_date.isoformat() if effective_date else None
        summary["market_records"] = [
            {
                "district": row.district,
                "market": row.market,
                "commodity": row.commodity,
                "variety": row.variety,
                "grade": row.grade,
                "modal_price_per_quintal": float(row.modal_price_per_quintal),
                "modal_price_per_kg": float(row.modal_price_per_kg),
                "source": row.source,
                "reporting_date": row.record_date.isoformat(),
            }
            for row in rows
        ]
    return summary


@router.post("/market-prices/refresh")
def refresh_market_prices(
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("market")),
):
    try:
        return MandiPriceService.refresh(db, force=True)
    except (RuntimeError, ValueError) as exc:
        cached_status = MandiPriceService.status(db)
        if cached_status["cache_used"]:
            return {
                **cached_status,
                "status": "stale",
                "error": str(exc),
                "message": "Refresh failed; the latest successfully stored market data remains available.",
            }
        raise HTTPException(status_code=503, detail="Market data could not be refreshed and no cached data is available.") from exc


@router.get("/eod/{report_date}")
def eod_report(report_date: str, db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    try:
        target_date = date.fromisoformat(report_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
    summary = db.query(DailySummary).filter(DailySummary.business_date == target_date).first()
    return DailySummaryService.get_for_date(db, target_date) if summary else {"available": False, "message": "No EOD summary has been generated for this date."}


@router.post("/eod/{report_date}")
def generate_eod_report(report_date: str, db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    try:
        return DailySummaryService.generate_for_date(db, date.fromisoformat(report_date))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="report_date must be YYYY-MM-DD") from exc


@router.post("/eod")
def generate_current_eod_report(db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    try:
        return DailySummaryService.generate_for_date(db, business_service_date())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/eod")
def eod_reports(db: Session = Depends(get_db), report_date: str | None = Query(default=None), _: object = Depends(require_permission("reports"))):
    if report_date is not None:
        try:
            target_date = date.fromisoformat(report_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
        return DailySummaryService.get_for_date(db, target_date)
    summary_rows = db.query(DailySummary).order_by(DailySummary.business_date.desc()).all()
    return {"summaries": [DailySummaryService.get_for_date(db, row.business_date) for row in summary_rows]}


@router.get("/weekly")
def weekly_report(start_date: str | None = Query(default=None), db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    if start_date is None:
        today = business_service_date()
        target = today - timedelta(days=today.weekday())
    else:
        try:
            target = date.fromisoformat(start_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD") from exc
    return WeeklyReportService.aggregate_week(db, target)


@router.get("/forecast")
def forecast_report(db: Session = Depends(get_db), ingredient_id: int | None = Query(default=None), _: object = Depends(require_permission("reports"))):
    from app.services.ai_learning_service import AIService

    return AIService.create_forecast(db, ingredient_id=ingredient_id, model_name="demand_forecast")


@router.get("/forecast-validation")
def forecast_validation(
    report_date: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("reports")),
):
    try:
        target_date = date.fromisoformat(report_date) if report_date else business_service_date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="report_date must be YYYY-MM-DD") from exc
    return ForecastValidationService.validate_day(db, target_date)


@router.get("/purchase-recommendations")
def purchase_recommendations(db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    from app.models.ingredient import Ingredient

    low_stock = db.query(Ingredient).filter(Ingredient.current_stock <= Ingredient.reorder_threshold).all()
    rows = [
        {
            "ingredient_id": item.id,
            "ingredient_code": item.code,
            "ingredient_name": item.name,
            "unit": item.unit,
            "current_stock": item.current_stock,
            "reorder_threshold": item.reorder_threshold,
            "recommended_order_quantity": max(0.0, float(item.reorder_threshold) - float(item.current_stock) + float(item.reorder_threshold) * 0.5),
        }
        for item in low_stock
    ]
    return {"available": bool(rows), "recommendations": rows, "message": "Purchase recommendations are derived only from live inventory data."}


@router.get("/summary")
def report_summary(db: Session = Depends(get_db), report_date: str | None = Query(default=None), _: object = Depends(require_permission("reports"))):
    if report_date is None:
        report_date = business_service_date().isoformat()
    try:
        target = date.fromisoformat(report_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
    return DailySummaryService.get_for_date(db, target)
