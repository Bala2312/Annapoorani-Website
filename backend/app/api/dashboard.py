from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.dashboard_service import DashboardService

router = APIRouter()


@router.get("/summary")
def dashboard_summary(
    daily_menu_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("dashboard")),
):
    try:
        return DashboardService.get_summary(db, daily_menu_id=daily_menu_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

