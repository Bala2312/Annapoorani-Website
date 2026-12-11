from sqlalchemy import Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="misc")
    market_commodity: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    current_stock: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reorder_threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    stock_batches: Mapped[list["StockBatch"]] = relationship(back_populates="ingredient")
    recipe_rows: Mapped[list["RecipeSOP"]] = relationship(back_populates="ingredient")
    inventory_movements: Mapped[list["InventoryMovement"]] = relationship(back_populates="ingredient")
