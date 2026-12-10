from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.inventory_service import InventoryService

router = APIRouter()


@router.get("/stock")
def list_stock(db: Session = Depends(get_db), _: object = Depends(require_permission("inventory"))):
    return InventoryService.get_stock_summary(db)


@router.post("/purchase")
def create_purchase(
    entry: dict,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("purchases")),
):
    try:
        return InventoryService.add_purchase_entry(db, entry, created_by=current_user.username)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
