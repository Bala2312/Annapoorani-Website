from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True, index=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    menu_label: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    image_url: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_combo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    recipes: Mapped[list["RecipeSOP"]] = relationship(back_populates="dish")
    components: Mapped[list["DishComponent"]] = relationship(
        foreign_keys="DishComponent.parent_dish_id",
        back_populates="parent_dish",
    )
    component_of: Mapped[list["DishComponent"]] = relationship(
        foreign_keys="DishComponent.component_dish_id",
        back_populates="component_dish",
    )
    menu_items: Mapped[list["DailyMenuItem"]] = relationship(back_populates="dish")
    order_items: Mapped[list["OrderItem"]] = relationship(back_populates="dish")


class DishComponent(Base):
    __tablename__ = "dish_components"
    __table_args__ = (
        UniqueConstraint("parent_dish_id", "component_dish_id", name="uq_component_combo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    parent_dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    component_dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False, index=True)
    quantity_per_unit: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    parent_dish: Mapped[Dish] = relationship(foreign_keys=[parent_dish_id], back_populates="components")
    component_dish: Mapped[Dish] = relationship(foreign_keys=[component_dish_id], back_populates="component_of")
