from datetime import datetime, timezone
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DailySummary(Base):
    __tablename__ = "daily_summaries"
    __table_args__ = (UniqueConstraint("business_date", name="uq_daily_summary_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    total_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_order_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_raw_material: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    orders_by_service: Mapped[str] = mapped_column(Text, default="{}")
    dishes_ordered: Mapped[str] = mapped_column(Text, default="{}")
    planned_production: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actual_production: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    yield_variance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ingredient_consumption: Mapped[str] = mapped_column(Text, default="{}")
    waste_quantities: Mapped[str] = mapped_column(Text, default="{}")
    shortages: Mapped[str] = mapped_column(Text, default="{}")
    allocation_totals: Mapped[str] = mapped_column(Text, default="{}")
    cost_analysis: Mapped[str] = mapped_column(Text, default="{}")
    service_reconciliation_status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    fulfilled_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_orders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unresolved_discrepancies: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
