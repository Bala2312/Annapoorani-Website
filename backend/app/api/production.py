from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.production_service import ProductionService

router = APIRouter()


class BatchStatusRequest(BaseModel):
    status: str


class AllocationRequest(BaseModel):
    daily_menu_id: int


@router.get("/batches/{daily_menu_id}")
def production_batches(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    return {"batches": ProductionService.create_production_batches(db, daily_menu_id)}


@router.post("/allocate")
def allocate_stock(payload: AllocationRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    try:
        return ProductionService.allocate_inventory_for_service(db, payload.daily_menu_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/batches/{batch_id}/status")
def update_batch_status(batch_id: int, payload: BatchStatusRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    try:
        return ProductionService.set_batch_status(db, batch_id, payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/lock-and-allocate")
def lock_and_allocate(payload: AllocationRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    try:
        return ProductionService.lock_and_allocate_service(db, payload.daily_menu_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
