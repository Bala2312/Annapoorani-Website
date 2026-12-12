from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False, index=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    favorite_dishes: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    dietary_preferences: Mapped[str] = mapped_column(Text, default="", nullable=False)
    allergy_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    communication_preferences: Mapped[str] = mapped_column(Text, default="", nullable=False)
    order_email_notifications: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    order_sms_notifications: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    user: Mapped["User"] = relationship(back_populates="customer_profile")
    addresses: Mapped[list["CustomerAddress"]] = relationship(back_populates="profile", cascade="all, delete-orphan")


class CustomerAddress(Base):
    __tablename__ = "customer_addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("customer_profiles.id"), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(50), default="Home", nullable=False)
    house_flat: Mapped[str] = mapped_column(String(150), nullable=False)
    street: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str] = mapped_column(String(150), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    pin_code: Mapped[str] = mapped_column(String(20), nullable=False)
    landmark: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    delivery_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    profile: Mapped["CustomerProfile"] = relationship(back_populates="addresses")
