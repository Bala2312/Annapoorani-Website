from pydantic import BaseModel


class DailySummaryResponse(BaseModel):
    total_orders: int = 0
    total_cost: float = 0.0
    groceries_used: float = 0.0
