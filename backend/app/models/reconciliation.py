from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ServiceReconciliation(Base):
    __tablename__ = "service_reconciliations"
    __table_args__ = (UniqueConstraint("daily_menu_id", name="uq_service_reconciliation_daily_menu"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    daily_menu_id: Mapped[int] = mapped_column(ForeignKey("daily_menus.id"), nullable=False, index=True)
    total_raw_material_used: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    market_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    details: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
