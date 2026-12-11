from datetime import datetime, timezone

from datetime import date

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class StockBatch(Base):
    __tablename__ = "stock_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity_received: Mapped[float] = mapped_column(Float, nullable=False)
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False)
    supplier: Mapped[str] = mapped_column(String(150), default="")
    received_on: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), default="system")

    ingredient: Mapped["Ingredient"] = relationship(back_populates="stock_batches")


class MarketPrice(Base):
    __tablename__ = "market_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    recorded_on: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    market: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    commodity: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    unit: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="available", nullable=False)
    minimum_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    maximum_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    modal_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    modality: Mapped[str] = mapped_column(String(50), default="market", nullable=False)
    retrieval_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MandiPriceRecord(Base):
    __tablename__ = "mandi_price_records"
    __table_args__ = (
        UniqueConstraint(
            "record_date",
            "state",
            "district",
            "market",
            "commodity",
            "variety",
            "grade",
            name="uq_mandi_price_record",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    record_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    district: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    commodity: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    variety: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    grade: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    minimum_price_per_quintal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    maximum_price_per_quintal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    modal_price_per_quintal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    modal_price_per_kg: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    source: Mapped[str] = mapped_column(String(150), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MandiPriceSyncRun(Base):
    __tablename__ = "mandi_price_sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(150), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    commodity_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latest_data_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    error_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    quantity_delta: Mapped[float] = mapped_column(Float, nullable=False)
    unit_cost: Mapped[float] = mapped_column(Float, default=0.0)
    reference_type: Mapped[str] = mapped_column(String(50), default="")
    reference_id: Mapped[str] = mapped_column(String(100), default="")
    notes: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    ingredient: Mapped["Ingredient"] = relationship(back_populates="inventory_movements")
