from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.reconciliation_service import ReconciliationService

router = APIRouter()


class ReconcileRequest(BaseModel):
    daily_menu_id: int


@router.get("/service/{daily_menu_id}")
def get_service_reconciliation(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("reconciliation"))):
    try:
        summary = ReconciliationService.get_service_summary(db, daily_menu_id)
        return summary
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@router.get("/service")
def list_service_reconciliations(daily_menu_id: int | None = None, db: Session = Depends(get_db), _: object = Depends(require_permission("reconciliation"))):
    if daily_menu_id is not None:
        summary = ReconciliationService.get_service_summary(db, daily_menu_id)
        return {"reconciliation": summary}
    rows = ReconciliationService.list_service_reconciliations(db)
    return {"reconciliations": rows}


@router.post("/run")
def run_reconciliation(payload: ReconcileRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("reconciliation"))):
    try:
        summary = ReconciliationService.reconcile_service(db, payload.daily_menu_id)
        return {"message": "Reconciliation completed", "reconciliation": summary}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

