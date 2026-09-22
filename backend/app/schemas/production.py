from pydantic import BaseModel, Field


class ProductionBatchCreate(BaseModel):
    daily_menu_id: int
    dish_id: int
    planned_quantity: float = Field(..., gt=0)
