from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.business_time import iso_utc
from app.core.pricing import round_rupees
from app.models.dish import Dish
from app.models.inventory import InventoryMovement
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.services.audit_service import AuditService

# An identical basket from the same customer inside this window is a resend, not a new order.
DUPLICATE_WINDOW = timedelta(minutes=2)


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
    def _order_totals(order: Order) -> dict:
        items = order.items
        if any(item.unit_price is None for item in items):
            return {"subtotal": None, "gst": None, "gst_rate_percent": float(order.gst_rate_percent), "total_amount": None}
        subtotal = round_rupees(sum(
            (Decimal(str(item.unit_price)) * int(item.quantity) for item in items),
            Decimal("0"),
        ))
        gst = round_rupees(subtotal * Decimal(str(order.gst_rate_percent)) / Decimal("100"))
        total = subtotal + gst + Decimal(str(order.delivery_fee or 0)) + Decimal(str(order.other_fees or 0))
        return {
            "subtotal": float(subtotal),
            "gst": float(gst),
            "gst_rate_percent": float(order.gst_rate_percent),
            "delivery_fee": float(order.delivery_fee or 0),
            "other_fees": float(order.other_fees or 0),
            "total_amount": float(total),
        }

    @staticmethod
    def find_recent_duplicate(
        db: Session,
        *,
        daily_menu_id: int,
        user_id: int | None,
        customer_name: str,
        customer_phone: str,
        delivery_address: str,
        notes: str,
        payment_provider: str,
        items: list[dict],
    ) -> Order | None:
        """The same basket sent again (phone retry, second tap after a slow reply).

        Locks the menu row first so two copies arriving together are handled
        one after the other. The lock is held until the caller commits.
        """
        db.query(DailyMenu.id).filter(DailyMenu.id == daily_menu_id).with_for_update().first()
        since = (datetime.now(timezone.utc) - DUPLICATE_WINDOW).replace(tzinfo=None)
        wanted = sorted((int(item["dish_id"]), int(item["quantity"]), item.get("notes") or "") for item in items)
        candidates = db.query(Order).filter(
            Order.daily_menu_id == daily_menu_id,
            Order.user_id == user_id if user_id is not None else Order.user_id.is_(None),
            Order.customer_phone == customer_phone,
            Order.customer_name == customer_name,
            Order.payment_provider == payment_provider,
            Order.placed_at >= since,
            Order.status.in_(["placed", "payment_pending", "included_in_batch", "confirmed"]),
        ).order_by(Order.id.desc()).all()
        for order in candidates:
            if (order.delivery_address or "") != delivery_address or (order.notes or "") != notes:
                continue
            if sorted((item.dish_id, item.quantity, item.notes or "") for item in order.items) == wanted:
                return order
        return None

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
        commit: bool = True,
    ) -> Order:
        if quantity <= 0:
            raise ValueError("Order quantity must be greater than zero.")

        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).with_for_update().first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status == "locked":
            raise ValueError("This service is locked. New orders are no longer accepted.")
        if daily_menu.status != "published":
            raise ValueError("This service is not open for orders.")
        if not OrderService._dish_is_on_menu(db, daily_menu_id, dish_id):
            raise ValueError("Dish is not available on the selected daily menu.")

        dish = db.query(Dish).filter(Dish.id == dish_id, Dish.is_active.is_(True)).first()
        if not dish:
            raise ValueError("Dish not found.")

        order = Order(
            daily_menu_id=daily_menu_id,
            user_id=user_id,
            status="placed",
            placed_at=datetime.now(timezone.utc),
            status_updated_at=datetime.now(timezone.utc),
            customer_name=customer_name,
            notes=notes,
        )
        db.add(order)
        db.flush()

        menu_item = db.query(DailyMenuItem).filter(
            DailyMenuItem.daily_menu_id == daily_menu_id,
            DailyMenuItem.dish_id == dish_id,
        ).first()
        item = OrderItem(
            order_id=order.id,
            dish_id=dish_id,
            quantity=int(quantity),
            unit_price=menu_item.unit_price if menu_item else None,
            notes=notes,
        )
        db.add(item)
        AuditService.write_log(
            db,
            action="order_created",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=user_id,
            details={"daily_menu_id": daily_menu_id, "dish_id": dish_id, "quantity": int(quantity), "customer_name": customer_name},
        )
        if commit:
            db.commit()
            db.refresh(order)
            db.refresh(item)
        return order

    @staticmethod
    def create_order_with_items(
        db: Session,
        *,
        daily_menu_id: int,
        user_id: int | None,
        customer_name: str = "",
        customer_phone: str | None = None,
        customer_email: str | None = None,
        notes: str = "",
        items: list[dict],
        require_price: bool = False,
        commit: bool = True,
    ) -> Order:
        """Create a single order with multiple items atomically."""
        if not items or len(items) == 0:
            raise ValueError("At least one order item is required.")

        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).with_for_update().first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status == "locked":
            raise ValueError("This service is locked. New orders are no longer accepted.")
        if daily_menu.status != "published":
            raise ValueError("This service is not open for orders.")

        menu_items = db.query(DailyMenuItem).filter(
            DailyMenuItem.daily_menu_id == daily_menu_id,
            DailyMenuItem.dish_id.in_({item.get("dish_id") for item in items}),
        ).all()
        menu_item_by_dish = {menu_item.dish_id: menu_item for menu_item in menu_items}

        # Validate all dishes are on menu
        for item in items:
            dish_id = item.get("dish_id")
            quantity = item.get("quantity", 1)
            if quantity <= 0:
                raise ValueError("Order quantity must be greater than zero.")
            if not OrderService._dish_is_on_menu(db, daily_menu_id, dish_id):
                dish = db.query(Dish).filter(Dish.id == dish_id).first()
                dish_name = dish.name if dish else f"ID {dish_id}"
                raise ValueError(f"Dish '{dish_name}' is not available on the selected daily menu.")
            menu_item = menu_item_by_dish.get(dish_id)
            if require_price and (
                menu_item is None
                or menu_item.unit_price is None
                or Decimal(str(menu_item.unit_price)) <= 0
            ):
                raise ValueError("A customer order cannot be placed until every menu item has a configured price.")
            if db.query(Dish.id).filter(Dish.id == dish_id, Dish.is_active.is_(True)).first() is None:
                raise ValueError(f"Dish ID {dish_id} is inactive and cannot be ordered.")

        order = Order(
            daily_menu_id=daily_menu_id,
            user_id=user_id,
            status="placed",
            placed_at=datetime.now(timezone.utc),
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_email=customer_email,
            notes=notes,
            status_updated_at=datetime.now(timezone.utc),
        )
        db.add(order)
        db.flush()

        for item in items:
            dish_id = item.get("dish_id")
            quantity = item.get("quantity", 1)
            item_notes = item.get("notes", "")
            menu_item = menu_item_by_dish.get(dish_id)
            order_item = OrderItem(
                order_id=order.id,
                dish_id=dish_id,
                quantity=int(quantity),
                unit_price=menu_item.unit_price if menu_item else None,
                notes=item_notes,
            )
            db.add(order_item)

        AuditService.write_log(
            db,
            action="order_created",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=user_id,
            details={"daily_menu_id": daily_menu_id, "items": items, "customer_name": customer_name, "guest_order": user_id is None},
        )
        if commit:
            db.commit()
            db.refresh(order)
        return order

    @staticmethod
    def add_order_item(db: Session, order_id: int, dish_id: int, quantity: int = 1, notes: str = "") -> OrderItem:
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("Order not found.")
        # Same order as "Lock service" (menu, then order), so the two cannot cross.
        db.query(DailyMenu.id).filter(DailyMenu.id == order.daily_menu_id).with_for_update().first()
        db.refresh(order, with_for_update=True)
        if order.status != "placed":
            raise ValueError("Locked or completed orders cannot be modified.")
        if quantity <= 0:
            raise ValueError("Order quantity must be greater than zero.")
        if not OrderService._dish_is_on_menu(db, order.daily_menu_id, dish_id):
            raise ValueError("Dish is not on the active menu for this order.")

        menu_item = db.query(DailyMenuItem).filter(
            DailyMenuItem.daily_menu_id == order.daily_menu_id,
            DailyMenuItem.dish_id == dish_id,
        ).first()
        item = OrderItem(
            order_id=order.id,
            dish_id=dish_id,
            quantity=int(quantity),
            unit_price=menu_item.unit_price if menu_item else None,
            notes=notes,
        )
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
        # Unpaid online checkouts stay hidden from the kitchen until Razorpay confirms them.
        orders = (
            db.query(Order)
            .filter(Order.daily_menu_id == daily_menu_id, Order.status != "payment_pending")
            .order_by(Order.placed_at.asc())
            .all()
        )
        return [
            {
                "id": order.id,
                "status": order.status,
                "customer_name": order.customer_name,
                "customer_phone": order.customer_phone,
                "customer_email": order.customer_email or (order.user.email if order.user else None),
                "placed_at": iso_utc(order.placed_at),
                "status_updated_at": iso_utc(order.status_updated_at),
                "confirmation_status": order.confirmation_status,
                "confirmed_at": iso_utc(order.confirmed_at),
                "delivery_address": order.delivery_address,
                "payment_status": order.payment_status,
                "payment_provider": order.payment_provider,
                "payment_reference": order.payment_reference,
                "source": order.source or "website",
                "refund_status": order.refund_status,
                "refund_amount": float(order.refund_amount or 0),
                "refund_reason": order.refund_reason,
                "refund_requested_at": iso_utc(order.refund_requested_at),
                "notes": order.notes,
                "allergy_notes": (
                    order.user.customer_profile.allergy_notes
                    if order.user and order.user.customer_profile else ""
                ) or "",
                "items": [
                    {
                        "id": item.id,
                        "dish_id": item.dish_id,
                        "dish_name": item.dish.name,
                        "quantity": item.quantity,
                        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                        "line_total": float(round_rupees(Decimal(str(item.unit_price)) * item.quantity)) if item.unit_price is not None else None,
                        "notes": item.notes,
                    }
                    for item in order.items
                ],
                **OrderService._order_totals(order),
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
        order.locked_at = datetime.now(timezone.utc)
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
    def lock_service_orders(db: Session, daily_menu_id: int, commit: bool = True):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).with_for_update().first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")
        if daily_menu.status not in {"published", "locked"}:
            raise ValueError("Open the service before locking orders.")

        orders = (
            db.query(Order).filter(Order.daily_menu_id == daily_menu_id).order_by(Order.id).with_for_update().all()
        )
        for order in orders:
            if order.status == "cancelled":
                continue
            if order.status == "placed":
                order.status = "included_in_batch"
                order.locked_at = datetime.now(timezone.utc)

        daily_menu.status = "locked"
        AuditService.write_log(
            db,
            action="service_locked",
            entity_type="daily_menu",
            entity_id=daily_menu_id,
            details={"orders_locked": len(orders), "meal_service": daily_menu.meal_service},
        )
        if commit:
            db.commit()
        return {"daily_menu_id": daily_menu_id, "orders_locked": len(orders), "status": daily_menu.status}

    @staticmethod
    def unlock_service_orders(db: Session, daily_menu_id: int):
        daily_menu = db.query(DailyMenu).filter(DailyMenu.id == daily_menu_id).first()
        if not daily_menu:
            raise ValueError("Daily menu not found.")

        if daily_menu.status != "locked":
            raise ValueError("Service is not locked.")
        allocated_stock = db.query(InventoryMovement.id).filter(
            InventoryMovement.reference_type == "service_lock",
            InventoryMovement.reference_id == str(daily_menu_id),
            InventoryMovement.movement_type == "ALLOCATION",
        ).first()
        if allocated_stock is not None:
            raise ValueError("This service cannot be reopened after inventory has been allocated.")

        orders = (
            db.query(Order).filter(Order.daily_menu_id == daily_menu_id).order_by(Order.id).with_for_update().all()
        )
        for order in orders:
            if order.status == "included_in_batch":
                order.status = "placed"
                order.locked_at = None

        daily_menu.status = "published"
        db.commit()
        AuditService.write_log(
            db,
            action="service_unlocked",
            entity_type="daily_menu",
            entity_id=daily_menu_id,
            details={"orders_unlocked": len(orders), "meal_service": daily_menu.meal_service},
        )
        return {"daily_menu_id": daily_menu_id, "orders_unlocked": len(orders), "status": daily_menu.status}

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
