from pydantic import BaseModel, Field


class StockPurchaseCreate(BaseModel):
    ingredient_id: int
    quantity: float = Field(..., gt=0)
    cost_per_unit: float = Field(..., gt=0)
    supplier: str = ""
    purchase_date: str
