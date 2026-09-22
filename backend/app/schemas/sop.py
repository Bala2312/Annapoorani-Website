from pydantic import BaseModel, Field


class DishCreate(BaseModel):
    name: str = Field(..., min_length=2)
    is_combo: bool = False


class IngredientRecipeRow(BaseModel):
    ingredient_id: int
    quantity_per_base_unit: float = Field(..., gt=0)
    base_unit_count: int = Field(..., gt=0)
