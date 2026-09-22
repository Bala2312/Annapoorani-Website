from pydantic import BaseModel, Field


class YieldLogCreate(BaseModel):
    production_batch_id: int
    actual_yield: float = Field(..., gt=0)
    remarks_text: str = ""
