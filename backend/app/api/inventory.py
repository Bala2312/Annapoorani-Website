from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.inventory_service import InventoryService

router = APIRouter()


@router.get("/stock")
def list_stock(db: Session = Depends(get_db), _: object = Depends(require_permission("inventory"))):
    return InventoryService.get_stock_summary(db)


@router.post("/purchase")
def create_purchase(entry: dict | None = None, db: Session = Depends(get_db), _: object = Depends(require_permission("purchases"))):
    return InventoryService.add_purchase_entry(db, entry)
