from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.ingredient import Ingredient
from app.models.user import User
from app.services.audit_service import AuditService
from pydantic import BaseModel, Field

router = APIRouter()

class StockItemBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=150)
    category: str = Field(..., min_length=1, max_length=80)
    unit: str = Field(..., min_length=1, max_length=50)
    market_commodity: str = Field(default="", max_length=120)
    is_active: bool = Field(default=True)

class StockItemCreate(StockItemBase):
    pass

class StockItemUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    category: Optional[str] = Field(None, min_length=1, max_length=80)
    unit: Optional[str] = Field(None, min_length=1, max_length=50)
    market_commodity: Optional[str] = Field(None, max_length=120)
    is_active: Optional[bool] = Field(None)

class StockItemResponse(StockItemBase):
    id: int

    class Config:
        from_attributes = True

@router.get("/", response_model=List[StockItemResponse])
def list_stock_items(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("stock_master"))
):
    items = db.query(Ingredient).offset(skip).limit(limit).all()
    return items

@router.get("/{stock_code}", response_model=StockItemResponse)
def get_stock_item(
    stock_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("stock_master"))
):
    item = db.query(Ingredient).filter(Ingredient.code == stock_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="Stock item not found")
    return item

@router.put("/{stock_code}", response_model=StockItemResponse)
def update_stock_item(
    stock_code: str,
    item_update: StockItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: object = Depends(require_permission("stock_master"))
):
    item = db.query(Ingredient).filter(Ingredient.code == stock_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="Stock item not found")
    
    # Keep track of old values for audit
    old_values = {
        "code": item.code,
        "name": item.name,
        "category": item.category,
        "unit": item.unit,
        "market_commodity": item.market_commodity,
        "is_active": item.is_active
    }
    
    # If code is being updated, check for uniqueness
    if item_update.code is not None and item_update.code != stock_code:
        existing = db.query(Ingredient).filter(Ingredient.code == item_update.code).first()
        if existing:
            raise HTTPException(status_code=400, detail="Stock code already exists")
        item.code = item_update.code
    
    if item_update.name is not None:
        item.name = item_update.name
    if item_update.category is not None:
        item.category = item_update.category
    if item_update.unit is not None:
        item.unit = item_update.unit
    if item_update.market_commodity is not None:
        item.market_commodity = item_update.market_commodity.strip()
    if item_update.is_active is not None:
        item.is_active = item_update.is_active
    
    db.commit()
    db.refresh(item)
    
    # Audit log
    new_values = {
        "code": item.code,
        "name": item.name,
        "category": item.category,
        "unit": item.unit,
        "market_commodity": item.market_commodity,
        "is_active": item.is_active
    }
    changed_fields = {k: {"old": old_values[k], "new": new_values[k]} for k in old_values if old_values[k] != new_values[k]}
    if changed_fields:
        AuditService.write_log(
            db,
            action="stock_item_updated",
            entity_type="ingredient",
            entity_id=item.id,
            actor_user_id=current_user.id,
            details={"changed_fields": changed_fields}
        )
        # Note: The owning service (this endpoint) will commit; the audit service flushed earlier, commit persists.
    
    return item
