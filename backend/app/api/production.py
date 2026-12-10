from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.models.dish import Dish
from app.models.production import ProductionBatch
from app.services.production_service import ProductionService

router = APIRouter()


class BatchStatusRequest(BaseModel):
    status: str


class AllocationRequest(BaseModel):
    daily_menu_id: int


@router.get("/batches/{daily_menu_id}")
def production_batches(daily_menu_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("production"))):
    batches = db.query(ProductionBatch).filter(ProductionBatch.daily_menu_id == daily_menu_id).all()
    dish_names = {}
    if batches:
        dish_names = dict(
            db.query(Dish.id, Dish.name)
            .filter(Dish.id.in_([batch.dish_id for batch in batches]))
            .all()
        )
    return {
        "batches": [
            {
                "batch_id": batch.id,
                "daily_menu_id": batch.daily_menu_id,
                "dish_id": batch.dish_id,
                "dish_name": dish_names.get(batch.dish_id, "Unknown"),
                "planned_quantity": float(batch.planned_quantity),
                "actual_quantity": float(batch.actual_quantity) if batch.actual_quantity else None,
                "status": batch.status,
            }
            for batch in batches
        ]
    }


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
