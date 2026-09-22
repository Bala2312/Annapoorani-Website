from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.chef_log_service import ChefLogService

router = APIRouter()


class YieldSubmitRequest(BaseModel):
    production_batch_id: int
    actual_yield: float
    remarks: str = ""


@router.get("/pending")
def pending_logs(db: Session = Depends(get_db), _: object = Depends(require_permission("chef_log"))):
    return {"logs": ChefLogService.list_pending_logs(db)}


@router.post("/submit")
def submit_log(payload: YieldSubmitRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("chef_log"))):
    try:
        entry = ChefLogService.record_yield(
            db,
            production_batch_id=payload.production_batch_id,
            actual_yield=payload.actual_yield,
            remarks_text=payload.remarks,
        )
        return {"message": "Yield logged", "yield_entry_id": entry.id, "variance": entry.variance}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

