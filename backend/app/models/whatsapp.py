from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WhatsAppSession(Base):
    """One WhatsApp customer's conversation with the ordering bot."""

    __tablename__ = "whatsapp_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wa_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    profile_name: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    state: Mapped[str] = mapped_column(String(30), default="idle", nullable=False)
    daily_menu_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON: {"items": {"<dish_id>": qty}, "pending_dish": id, "page": n, "seen": [message ids]}
    cart: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    door_number: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    last_order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when they wrote while the kitchen was closed: "notify me when you're live".
    waitlisted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
