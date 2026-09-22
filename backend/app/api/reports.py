from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.reporting_service import DailySummaryService, WeeklyReportService

router = APIRouter()


@router.get("/eod/{report_date}")
def eod_report(report_date: str, db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    try:
        target_date = date.fromisoformat(report_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
    return DailySummaryService.get_for_date(db, target_date)


@router.get("/eod")
def eod_reports(db: Session = Depends(get_db), report_date: str | None = Query(default=None), _: object = Depends(require_permission("reports"))):
    if report_date is not None:
        try:
            target_date = date.fromisoformat(report_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
        return DailySummaryService.get_for_date(db, target_date)
    summary_rows = db.query(__import__("backend.app.models.daily_summary", fromlist=["DailySummary"]).DailySummary).order_by(__import__("backend.app.models.daily_summary", fromlist=["DailySummary"]).DailySummary.business_date.desc()).all()
    return {"summaries": [DailySummaryService.get_for_date(db, row.business_date) for row in summary_rows]}


@router.get("/weekly")
def weekly_report(start_date: str | None = Query(default=None), db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    if start_date is None:
        target = date.today() - __import__("datetime").timedelta(days=date.today().weekday())
    else:
        try:
            target = date.fromisoformat(start_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD") from exc
    return WeeklyReportService.aggregate_week(db, target)


@router.get("/forecast")
def forecast_report(db: Session = Depends(get_db), ingredient_id: int | None = Query(default=None), _: object = Depends(require_permission("reports"))):
    from backend.app.services.ai_learning_service import AIService

    return AIService.create_forecast(db, ingredient_id=ingredient_id, model_name="demand_forecast")


@router.get("/purchase-recommendations")
def purchase_recommendations(db: Session = Depends(get_db), _: object = Depends(require_permission("reports"))):
    from backend.app.models.ingredient import Ingredient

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
        report_date = date.today().isoformat()
    try:
        target = date.fromisoformat(report_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Report date must be YYYY-MM-DD") from exc
    return DailySummaryService.get_for_date(db, target)
