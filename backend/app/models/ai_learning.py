from datetime import datetime, timezone
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ForecastResult(Base):
    __tablename__ = "forecast_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ingredient_id: Mapped[int | None] = mapped_column(ForeignKey("ingredients.id"), nullable=True, index=True)
    dish_id: Mapped[int | None] = mapped_column(ForeignKey("dishes.id"), nullable=True, index=True)
    period: Mapped[str] = mapped_column(String(50), default="weekly", nullable=False)
    prediction_type: Mapped[str] = mapped_column(String(50), default="demand", nullable=False)
    predicted_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    suggested_purchase_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actual_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_name: Mapped[str] = mapped_column(String(100), default="demand_forecast", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class ModelUpdateLog(Base):
    __tablename__ = "model_update_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    model_family: Mapped[str] = mapped_column(String(50), default="forecast", nullable=False)
    update_type: Mapped[str] = mapped_column(String(50), default="incremental", nullable=False)
    metric_name: Mapped[str] = mapped_column(String(50), default="mae", nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="ok", nullable=False)
    details: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class LearningObservation(Base):
    __tablename__ = "learning_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    model_family: Mapped[str] = mapped_column(String(50), default="forecast", nullable=False)
    observation_type: Mapped[str] = mapped_column(String(50), default="demand", nullable=False)
    ingredient_id: Mapped[int | None] = mapped_column(ForeignKey("ingredients.id"), nullable=True, index=True)
    dish_id: Mapped[int | None] = mapped_column(ForeignKey("dishes.id"), nullable=True, index=True)
    predicted_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actual_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    error: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    details: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class IngredientLearningSignal(Base):
    __tablename__ = "ingredient_learning_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    yield_entry_id: Mapped[int] = mapped_column(ForeignKey("yield_entries.id"), nullable=False, index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), nullable=False, index=True)
    predicted_waste_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actual_waste_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    difference: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
