from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.models.dish import Dish
from backend.app.models.menu import DailyMenu, DailyMenuItem
from backend.app.models.order import Order, OrderItem
from backend.app.services.audit_service import AuditService


class OrderService:
    """Service layer for order capture and locking."""

    @staticmethod
    def _dish_is_on_menu(db: Session, daily_menu_id: int, dish_id: int) -> bool:
        return (
            db.query(DailyMenuItem)
            .filter(DailyMenuItem.daily_menu_id == daily_menu_id, DailyMenuItem.dish_id == dish_id)
            .first()
            is not None
        )

    @staticmethod
    def create_order(
        db: Session,
        *,
        daily_menu_id: int,
        user_id: int,
        dish_id: int,
        quantity: int = 1,
        customer_name: str = "",
        notes: str = "",
    ) -> Order:
        if quantity <= 0:
            raise ValueError("Order quantity must be greater than zero.")

        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status == "locked":
            raise ValueError("This service is locked. New orders are no longer accepted.")
        if not OrderService._dish_is_on_menu(db, daily_menu_id, dish_id):
            raise ValueError("Dish is not available on the selected daily menu.")

        dish = db.query(Dish).filter(Dish.id == dish_id).first()
        if not dish:
            raise ValueError("Dish not found.")

        order = Order(
            daily_menu_id=daily_menu_id,
            user_id=user_id,
            status="placed",
            placed_at=datetime.utcnow(),
            customer_name=customer_name,
            notes=notes,
        )
        db.add(order)
        db.flush()

        item = OrderItem(order_id=order.id, dish_id=dish_id, quantity=int(quantity), notes=notes)
        db.add(item)
        db.commit()
        db.refresh(order)
        db.refresh(item)
        AuditService.write_log(
            db,
            action="order_created",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=user_id,
            details={"daily_menu_id": daily_menu_id, "dish_id": dish_id, "quantity": int(quantity), "customer_name": customer_name},
        )
        return order

    @staticmethod
    def add_order_item(db: Session, order_id: int, dish_id: int, quantity: int = 1, notes: str = "") -> OrderItem:
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("Order not found.")
        if order.status != "placed":
            raise ValueError("Locked or completed orders cannot be modified.")
        if quantity <= 0:
            raise ValueError("Order quantity must be greater than zero.")
        if not OrderService._dish_is_on_menu(db, order.daily_menu_id, dish_id):
            raise ValueError("Dish is not on the active menu for this order.")

        item = OrderItem(order_id=order.id, dish_id=dish_id, quantity=int(quantity), notes=notes)
        db.add(item)
        db.commit()
        db.refresh(item)
        AuditService.write_log(
            db,
            action="order_modified",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=order.user_id,
            details={"dish_id": dish_id, "quantity": int(quantity), "notes": notes},
        )
        return item

    @staticmethod
    def list_service_orders(db: Session, daily_menu_id: int):
        orders = db.query(Order).filter(Order.daily_menu_id == daily_menu_id).order_by(Order.placed_at.asc()).all()
        return [
            {
                "id": order.id,
                "status": order.status,
                "customer_name": order.customer_name,
                "items": [
                    {"id": item.id, "dish_id": item.dish_id, "quantity": item.quantity, "notes": item.notes}
                    for item in order.items
                ],
            }
            for order in orders
        ]

    @staticmethod
    def lock_order(db: Session, order_id: int) -> Order:
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("Order not found.")
        if order.status in {"included_in_batch", "fulfilled", "cancelled"}:
            return order
        if order.status != "placed":
            raise ValueError("Only placed orders can be locked.")
        order.status = "included_in_batch"
        order.locked_at = datetime.utcnow()
        db.commit()
        db.refresh(order)
        AuditService.write_log(
            db,
            action="order_locked",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=order.user_id,
            details={"locked_at": order.locked_at.isoformat()},
        )
        return order

    @staticmethod
    def lock_service_orders(db: Session, daily_menu_id: int):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")

        orders = db.query(Order).filter(Order.daily_menu_id == daily_menu_id).all()
        for order in orders:
            if order.status == "cancelled":
                continue
            order.status = "included_in_batch"
            order.locked_at = datetime.utcnow()

        daily_menu.status = "locked"
        db.commit()
        AuditService.write_log(
            db,
            action="service_locked",
            entity_type="daily_menu",
            entity_id=daily_menu_id,
            details={"orders_locked": len(orders), "meal_service": daily_menu.meal_service},
        )
        return {"daily_menu_id": daily_menu_id, "orders_locked": len(orders), "status": daily_menu.status}

    @staticmethod
    def cancel_order(db: Session, order_id: int, reason: str = "") -> Order:
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("Order not found.")
        if order.status == "cancelled":
            return order
        order.status = "cancelled"
        db.commit()
        AuditService.write_log(
            db,
            action="order_cancelled",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=order.user_id,
            details={"reason": reason},
        )
        return order

    @staticmethod
    def get_order(db: Session, order_id: int) -> Order | None:
        return db.query(Order).filter(Order.id == order_id).first()
