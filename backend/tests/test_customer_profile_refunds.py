from datetime import date

from app.api.customer import AddressInput, ProfileUpdate, get_profile, save_address, update_profile
from app.api.orders import CancelRequest, cancel_my_order, request_my_refund
from app.models.customer_profile import CustomerAddress
from app.models.dish import Dish
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.order import Order, OrderItem
from app.models.role import Role
from app.models.user import User
from app.core.security import hash_password


def _customer(db):
    role = db.query(Role).filter(Role.name == "customer").first()
    if role is None:
        role = Role(name="customer", description="Customer")
        db.add(role)
        db.flush()
    user = User(
        username="profile_customer",
        email="profile@example.com",
        mobile_number="+919876543210",
        password_hash=hash_password("StrongPass!123"),
        full_name="Profile Customer",
        role_id=role.id,
        is_active=True,
        otp_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_customer_profile_and_saved_address(db):
    user = _customer(db)
    update_profile(
        ProfileUpdate(
            full_name="Updated Customer",
            age=30,
            sex="Female",
            favorite_dishes=["Idli", "Dosa"],
            dietary_preferences="Vegetarian",
            allergy_notes="peanuts, milk",
            communication_preferences="Email",
        ),
        db=db,
        current_user=user,
    )

    save_address(
        AddressInput(
            label="Home",
            house_flat="12A",
            street="Temple Road",
            area="Town",
            city="Coimbatore",
            pin_code="641001",
            landmark="Near temple",
            delivery_instructions="Call on arrival",
            is_default=True,
        ),
        db=db,
        current_user=user,
    )

    result = get_profile(db=db, current_user=user)
    assert result["profile"]["name"] == "Updated Customer"
    assert result["profile"]["allergy_notes"] == "peanuts, milk"
    assert result["addresses"][0]["label"] == "Home"
    assert db.query(CustomerAddress).filter(CustomerAddress.user_id == user.id).count() == 1


def test_cancellation_and_paid_refund_request(db):
    user = _customer(db)
    dish = Dish(code="REFUND", name="Refund Dish", is_active=True)
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add_all([dish, menu])
    db.flush()
    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1, unit_price=100))
    db.flush()

    order = Order(
        daily_menu_id=menu.id,
        user_id=user.id,
        status="confirmed",
        customer_name="Profile Customer",
        confirmation_status="confirmed",
        payment_status="paid",
        delivery_fee=20,
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=2, unit_price=100))
    db.commit()

    cancelled = cancel_my_order(order.id, CancelRequest(reason="Cannot receive delivery"), db=db, current_user=user)
    assert cancelled["status"] == "cancelled"
    assert cancelled["refund_status"] == "requested"

    db.refresh(order)
    assert order.status == "cancelled"
    assert order.refund_status == "requested"
    assert order.refund_amount == 220
