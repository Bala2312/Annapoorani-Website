from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.production_service import ProductionService

router = APIRouter()


class BatchStatusRequest(BaseModel):
    status: str


class AllocationRequest(BaseModel):
    daily_menu_id: int


@router.get("/batches/{daily_menu_id}")
def production_batches(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    try:
        from app.models.production import ProductionBatch
        from app.models.dish import Dish

        batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == daily_menu_id).all()
        return {
            "batches": [
                {
                    "batch_id": batch.id,
                    "daily_menu_id": batch.daily_menu_id,
                    "dish_id": batch.dish_id,
                    "dish_name": db.query(Dish).filter(Dish.id == batch.dish_id).first().name if db.query(Dish).filter(Dish.id == batch.dish_id).first() else "Unknown",
                    "planned_quantity": float(batch.planned_quantity),
                    "actual_quantity": float(batch.actual_quantity) if batch.actual_quantity else None,
                    "status": batch.status,
                }
                for batch in batches
            ]
        }
    except Exception as exc:
        return {"batches": []}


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
