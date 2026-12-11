from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ProductionBatch(Base):
    __tablename__ = "production_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    daily_menu_id: Mapped[int] = mapped_column(ForeignKey("daily_menus.id"), nullable=False, index=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    planned_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    actual_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="planned", nullable=False)
    sop_snapshot: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    yield_entry: Mapped["YieldEntry"] = relationship(back_populates="production_batch")
    consumptions: Mapped[list["StockConsumption"]] = relationship(back_populates="production_batch")


class StockConsumption(Base):
    __tablename__ = "stock_consumptions"
    __table_args__ = (UniqueConstraint("production_batch_id", "ingredient_id", name="uq_stock_consumption_batch_ingredient"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    production_batch_id: Mapped[int] = mapped_column(ForeignKey("production_batches.id"), nullable=False, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity_required: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    predicted_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_allocated: Mapped[float] = mapped_column(Float, nullable=False)
    quantity_used: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    quantity_returned: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    quantity_wasted: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    quantity_shortage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    usage_source: Mapped[str] = mapped_column(String(30), default="estimated", nullable=False)

    production_batch: Mapped[ProductionBatch] = relationship(back_populates="consumptions")
