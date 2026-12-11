from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class DailyMenu(Base):
    __tablename__ = "daily_menus"
    __table_args__ = (
        UniqueConstraint("service_date", "meal_service", name="uq_daily_menu_service"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    service_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal_service: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), default="draft")
    cutoff_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    items: Mapped[list["DailyMenuItem"]] = relationship(back_populates="daily_menu")
    orders: Mapped[list["Order"]] = relationship(back_populates="daily_menu")


class DailyMenuItem(Base):
    __tablename__ = "daily_menu_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    daily_menu_id: Mapped[int] = mapped_column(ForeignKey("daily_menus.id"), nullable=False, index=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unit_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)

    daily_menu: Mapped[DailyMenu] = relationship(back_populates="items")
    dish: Mapped["Dish"] = relationship(back_populates="menu_items")
