from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.chef_log_service import ChefLogService

router = APIRouter()


class WasteInput(BaseModel):
    ingredient_id: int = Field(gt=0)
    wasted_quantity: float = Field(ge=0, allow_inf_nan=False)


class IngredientUsageInput(BaseModel):
    ingredient_id: int = Field(gt=0)
    quantity_used: float = Field(ge=0, allow_inf_nan=False)
    quantity_returned: float = Field(ge=0, allow_inf_nan=False)
    quantity_wasted: float = Field(ge=0, allow_inf_nan=False)


class YieldSubmitRequest(BaseModel):
    production_batch_id: int
    actual_yield: float = Field(ge=0, allow_inf_nan=False)
    remarks: str = Field(default="", max_length=500)
    structured_waste: list[WasteInput] = Field(default_factory=list)
    structured_usage: list[IngredientUsageInput] | None = None


@router.get("/pending")
def pending_logs(db: Session = Depends(get_db), _: object = Depends(require_permission("chef_log"))):
    return {"logs": ChefLogService.list_pending_logs(db)}


@router.post("/submit")
def submit_log(
    payload: YieldSubmitRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("chef_log")),
):
    try:
        entry = ChefLogService.record_yield(
            db,
            production_batch_id=payload.production_batch_id,
            actual_yield=payload.actual_yield,
            remarks_text=payload.remarks,
            structured_waste=[item.model_dump() for item in payload.structured_waste],
            structured_usage=(
                [item.model_dump() for item in payload.structured_usage]
                if payload.structured_usage is not None
                else None
            ),
            actor_user_id=current_user.id,
        )
        return {"message": "Yield logged", "yield_entry_id": entry.id, "variance": entry.variance}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

