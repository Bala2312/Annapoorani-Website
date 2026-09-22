from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


class RecipeSOP(Base):
    __tablename__ = "recipe_sops"
    __table_args__ = (
        UniqueConstraint("dish_id", "ingredient_id", "version_number", name="uq_recipe_per_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity_per_base_unit: Mapped[float] = mapped_column(Float, nullable=False)
    base_unit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    notes: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    dish: Mapped["Dish"] = relationship(back_populates="recipes")
    ingredient: Mapped["Ingredient"] = relationship(back_populates="recipe_rows")
