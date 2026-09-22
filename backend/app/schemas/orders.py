from pydantic import BaseModel, Field


class OrderLine(BaseModel):
    dish_id: int
    quantity: int = Field(..., gt=0)


class OrderCreate(BaseModel):
    daily_menu_id: int
    items: list[OrderLine]
