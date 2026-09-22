from pydantic import BaseModel, Field


class DailyMenuCreate(BaseModel):
    service_date: str
    meal_service: str = Field(..., min_length=2)
