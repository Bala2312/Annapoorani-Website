from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


class YieldEntry(Base):
    __tablename__ = "yield_entries"
    __table_args__ = (UniqueConstraint("production_batch_id", name="uq_yield_entry_per_batch"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    production_batch_id: Mapped[int] = mapped_column(ForeignKey("production_batches.id"), nullable=False, index=True)
    actual_yield: Mapped[float] = mapped_column(Float, nullable=False)
    remarks_text: Mapped[str] = mapped_column(String(500), default="")
    variance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    production_batch: Mapped["ProductionBatch"] = relationship(back_populates="yield_entry")
    waste_records: Mapped[list["WasteDecomposition"]] = relationship(back_populates="yield_entry")


class WasteDecomposition(Base):
    __tablename__ = "waste_decompositions"
    __table_args__ = (UniqueConstraint("yield_entry_id", "ingredient_id", name="uq_waste_per_yield_ingredient"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    yield_entry_id: Mapped[int] = mapped_column(ForeignKey("yield_entries.id"), nullable=False, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    wasted_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), default="")

    yield_entry: Mapped[YieldEntry] = relationship(back_populates="waste_records")
