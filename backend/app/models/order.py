from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    daily_menu_id: Mapped[int] = mapped_column(ForeignKey("daily_menus.id"), nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(50), default="placed", nullable=False)
    placed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    customer_name: Mapped[str] = mapped_column(String(150), default="")
    customer_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str] = mapped_column(String(255), default="")
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_fee: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    other_fees: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    gst_rate_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=18.0, nullable=False)
    payment_status: Mapped[str] = mapped_column(String(50), default="unpaid", nullable=False)
    payment_provider: Mapped[str] = mapped_column(String(50), default="manual", nullable=False)
    payment_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    refund_status: Mapped[str] = mapped_column(String(50), default="none", nullable=False)
    refund_amount: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    confirmation_status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_requested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Where the order came from: "website" or "whatsapp".
    source: Mapped[str] = mapped_column(String(20), default="website", server_default="website", nullable=False)

    daily_menu: Mapped["DailyMenu"] = relationship(back_populates="orders")
    user: Mapped["User"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    unit_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    notes: Mapped[str] = mapped_column(String(255), default="")

    order: Mapped[Order] = relationship(back_populates="items")
    dish: Mapped["Dish"] = relationship(back_populates="order_items")
