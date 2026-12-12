from datetime import date

from app.core.security import create_access_token, hash_password
from app.models.dish import Dish
from app.models.menu import DailyMenu, DailyMenuItem
from app.models.notification import Notification
from app.models.order import Order, OrderItem
from app.models.order_notification import OrderNotificationOutbox
from app.models.role import Role
from app.models.support import SupportTicket
from app.models.user import User


def _user(db, username: str, role_name: str) -> User:
    role = db.query(Role).filter(Role.name == role_name).first()
    if role is None:
        role = Role(name=role_name, description=role_name.title())
        db.add(role)
        db.flush()
    user = User(
        username=username,
        email=f"{username}@example.com",
        mobile_number=f"+919876{sum(map(ord, username)) % 1000000:06d}",
        password_hash=hash_password("StrongPass!123"),
        full_name=username.title(),
        role_id=role.id,
        is_active=True,
        otp_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(user.username, token_version=user.token_version)
    return {"Authorization": f"Bearer {token}"}


def test_ticket_image_reply_resolution_feedback_and_access_control(db, client):
    customer = _user(db, "ticketcustomer", "customer")
    admin = _user(db, "ticketadmin", "admin")
    customer_headers = _headers(customer)
    admin_headers = _headers(admin)

    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    dish = Dish(code="TICKET_ORDER_DISH", name="Ticket order dish", is_active=True)
    db.add_all([menu, dish])
    db.flush()
    order = Order(
        daily_menu_id=menu.id,
        user_id=customer.id,
        status="placed",
        customer_name=customer.full_name,
        customer_email=customer.email,
        customer_phone=customer.mobile_number,
        delivery_address="21 Green Street",
        gst_rate_percent=0,
        delivery_fee=12,
        other_fees=3,
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=2, unit_price=50, notes="No chilli"))
    db.commit()

    created = client.post(
        "/api/support/tickets",
        headers=customer_headers,
        data={
            "subject": "Missing item in order",
            "category": "order",
            "message": "One item was missing from my delivery.",
            "order_id": str(order.id),
        },
        files=[("files", ("proof.png", b"\x89PNG\r\n\x1a\nproof", "image/png"))],
    )
    assert created.status_code == 200
    ticket = created.json()["ticket"]
    ticket_id = ticket["id"]
    attachment_id = ticket["messages"][0]["attachments"][0]["id"]
    assert created.json()["admin_notified"] == 1
    admin_notifications = client.get("/api/notifications/", headers=admin_headers)
    assert admin_notifications.status_code == 200
    assert any("New support ticket" in row["title"] for row in admin_notifications.json()["notifications"])

    invalid_upload = client.post(
        "/api/support/tickets",
        headers=customer_headers,
        data={
            "subject": "Unsupported attachment",
            "category": "general",
            "message": "This upload should be rejected.",
        },
        files=[("files", ("proof.txt", b"not an image", "text/plain"))],
    )
    assert invalid_upload.status_code == 415

    image = client.get(f"/api/support/attachments/{attachment_id}", headers=customer_headers)
    assert image.status_code == 200
    assert image.content.startswith(b"\x89PNG")

    db.add(Notification(
        user_id=customer.id,
        category="account",
        title="Account notice",
        message="Your account settings were updated.",
    ))
    db.commit()

    outsider = _user(db, "ticketoutsider", "customer")
    assert client.get(
        f"/api/support/tickets/{ticket_id}",
        headers=_headers(outsider),
    ).status_code == 404
    assert client.get(
        f"/api/support/attachments/{attachment_id}",
        headers=_headers(outsider),
    ).status_code == 404
    assert client.get("/api/support/tickets", headers=customer_headers).status_code == 403
    export = client.get("/api/customer/account/export", headers=customer_headers)
    assert export.status_code == 200
    export_data = export.json()
    exported_order = export_data["orders"][0]
    assert exported_order["gst_rate_percent"] == 0
    assert exported_order["delivery_fee"] == 12
    assert exported_order["other_fees"] == 3
    assert exported_order["items"][0]["notes"] == "No chilli"
    exported_ticket = export_data["support_tickets"][0]
    assert exported_ticket["order_id"] == order.id
    assert exported_ticket["messages"][0]["attachments"][0]["content_base64"]
    assert export_data["notifications"][0]["title"] == "Account notice"

    replied = client.post(
        f"/api/support/tickets/{ticket_id}/messages",
        headers=admin_headers,
        data={"message": "We are checking the packing record."},
    )
    assert replied.status_code == 200
    assert len(replied.json()["ticket"]["messages"]) == 2
    customer_reply = client.post(
        f"/api/support/tickets/{ticket_id}/messages",
        headers=customer_headers,
        data={"message": "I have added another detail."},
    )
    assert customer_reply.status_code == 200
    assert len(customer_reply.json()["ticket"]["messages"]) == 3

    early_feedback = client.post(
        f"/api/support/tickets/{ticket_id}/feedback",
        headers=customer_headers,
        json={"rating": 5, "feedback": "Not yet resolved."},
    )
    assert early_feedback.status_code == 409

    resolved = client.post(f"/api/support/tickets/{ticket_id}/resolve", headers=admin_headers)
    assert resolved.status_code == 200
    assert resolved.json()["ticket"]["status"] == "awaiting_feedback"
    assert client.post(
        f"/api/support/tickets/{ticket_id}/messages",
        headers=customer_headers,
        data={"message": "One more detail."},
    ).status_code == 409

    feedback = client.post(
        f"/api/support/tickets/{ticket_id}/feedback",
        headers=customer_headers,
        json={"rating": 5, "feedback": "Quick and helpful support."},
    )
    assert feedback.status_code == 200
    assert feedback.json()["ticket"]["status"] == "closed"
    assert feedback.json()["ticket"]["feedback_rating"] == 5

    history = client.get("/api/support/tickets?status=closed", headers=admin_headers)
    assert history.status_code == 200
    closed = history.json()["tickets"][0]
    assert closed["customer"]["name"] == customer.full_name
    assert closed["feedback"] == "Quick and helpful support."

    db.add(OrderNotificationOutbox(
        order_id=order.id,
        channel="email",
        recipient=customer.email,
        subject="Order update",
        body="Private order update",
    ))
    db.commit()
    deletion = client.request(
        "DELETE",
        "/api/customer/account",
        headers=customer_headers,
        json={"current_password": "StrongPass!123", "confirmation": "DELETE ACCOUNT"},
    )
    assert deletion.status_code == 200
    assert db.query(OrderNotificationOutbox).filter_by(order_id=order.id).count() == 0
    assert db.query(Order).filter_by(id=order.id).one().user_id is None


def test_admin_ticket_queue_is_paginated_and_returns_summaries_only(db, client):
    customer = _user(db, "paginatedcustomer", "customer")
    admin = _user(db, "paginatedadmin", "admin")
    db.add_all([
        SupportTicket(
            user_id=customer.id,
            subject=f"Question {index}",
            category="general",
            status="open",
        )
        for index in range(3)
    ])
    db.commit()

    first_page = client.get(
        "/api/support/tickets?page=1&page_size=2",
        headers=_headers(admin),
    )
    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["pages"] == 2
    assert len(first_page.json()["tickets"]) == 2
    assert "messages" not in first_page.json()["tickets"][0]

    second_page = client.get(
        "/api/support/tickets?page=2&page_size=2",
        headers=_headers(admin),
    )
    assert second_page.status_code == 200
    assert len(second_page.json()["tickets"]) == 1


def test_contact_verification_password_change_export_and_account_deletion(db, client, monkeypatch):
    from app.api.customer import contact_change_limiter
    from app.services.email_service import EmailService
    from app.services.sms_service import SMSService

    contact_change_limiter.clear()
    customer = _user(db, "lifecyclecustomer", "customer")
    headers = _headers(customer)
    monkeypatch.setattr(EmailService, "send_otp", lambda _db, email: {"status": "sent", "email": email})
    monkeypatch.setattr(EmailService, "verify_otp", lambda _db, _email, code: code == "123456")
    monkeypatch.setattr(SMSService, "send_otp", lambda _db, phone: {"status": "sent", "phone": phone})
    monkeypatch.setattr(SMSService, "verify_otp", lambda _db, _phone, code: code == "654321")

    requested_email = client.post(
        "/api/customer/account/email/request",
        headers=headers,
        json={"email": "new-address@example.com"},
    )
    assert requested_email.status_code == 200
    bad_email = client.post(
        "/api/customer/account/email/confirm",
        headers=headers,
        json={"email": "new-address@example.com", "otp": "000000"},
    )
    assert bad_email.status_code == 400
    confirmed_email = client.post(
        "/api/customer/account/email/confirm",
        headers=headers,
        json={"email": "new-address@example.com", "otp": "123456"},
    )
    assert confirmed_email.status_code == 200

    requested_phone = client.post(
        "/api/customer/account/phone/request",
        headers=headers,
        json={"phone": "+1 (555) 222-3333"},
    )
    assert requested_phone.status_code == 200
    confirmed_phone = client.post(
        "/api/customer/account/phone/confirm",
        headers=headers,
        json={"phone": "+15552223333", "otp": "654321"},
    )
    assert confirmed_phone.status_code == 200

    exported = client.get("/api/customer/account/export", headers=headers)
    assert exported.status_code == 200
    assert exported.json()["account"]["email"] == "new-address@example.com"

    changed = client.post(
        "/api/customer/account/password",
        headers=headers,
        json={"current_password": "StrongPass!123", "new_password": "NewStrongPass!456"},
    )
    assert changed.status_code == 200
    assert client.get("/api/customer/account/export", headers=headers).status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"username": customer.username, "password": "NewStrongPass!456"},
    )
    assert login.status_code == 200
    new_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    deletion = client.request(
        "DELETE",
        "/api/customer/account",
        headers=new_headers,
        json={"current_password": "NewStrongPass!456", "confirmation": "DELETE ACCOUNT"},
    )
    assert deletion.status_code == 200
    assert "permanently deleted" in deletion.json()["message"].lower()
    assert client.get("/api/customer/account/export", headers=new_headers).status_code == 401
    assert db.query(User).filter(User.id == customer.id).first() is None


def test_order_status_notifies_and_receipt_uses_order_tax_and_fee_snapshot(db, client, monkeypatch):
    from app.services import order_notification_service
    from app.services.email_service import EmailService
    from app.services.sms_service import SMSService

    admin = _user(db, "invoiceadmin", "admin")
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    dish = Dish(code="INVOICE_DISH", name="Invoice Idli", is_active=True)
    db.add_all([menu, dish])
    db.flush()
    db.add(DailyMenuItem(daily_menu_id=menu.id, dish_id=dish.id, display_order=1, unit_price=100))
    order = Order(
        daily_menu_id=menu.id,
        status="placed",
        customer_name="Receipt Customer",
        customer_email="receipt@example.com",
        customer_phone="+919876543210",
        delivery_address="12 Temple Street, Coimbatore",
        delivery_fee=20,
        other_fees=5,
        gst_rate_percent=18,
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=2, unit_price=100))
    db.commit()

    emails = []
    messages = []
    monkeypatch.setattr(EmailService, "is_configured", lambda: True)
    monkeypatch.setattr(EmailService, "send_email", lambda **kwargs: emails.append(kwargs))
    monkeypatch.setattr(order_notification_service.config, "APP_ENV", "development")
    monkeypatch.setattr(order_notification_service.config, "SMS_CONFIGURED", True)
    monkeypatch.setattr(SMSService, "send_message", lambda phone, body: messages.append((phone, body)))
    headers = _headers(admin)

    preparing = client.post(
        f"/api/orders/{order.id}/status",
        headers=headers,
        json={"status": "preparing"},
    )
    assert preparing.status_code == 200
    assert preparing.json()["notification_delivery"] == {"email": "sent", "sms": "sent"}
    assert "payment pending" in emails[0]["subject"]
    assert "261.00" in emails[0]["html_body"]
    assert messages[0][0] == "+919876543210"

    invalid_transition = client.post(
        f"/api/orders/{order.id}/status",
        headers=headers,
        json={"status": "delivered"},
    )
    assert invalid_transition.status_code == 409

    invoice = client.get(f"/api/orders/{order.id}/invoice", headers=headers)
    assert invoice.status_code == 200
    assert "12 Temple Street, Coimbatore" in invoice.text
    assert "GST (18.00%)" in invoice.text
    assert "261.00" in invoice.text

    payment = client.post(
        f"/api/orders/{order.id}/payment",
        headers=headers,
        json={"payment_status": "paid", "payment_reference": "TXN-123"},
    )
    assert payment.status_code == 200
    assert payment.json()["notification_delivery"]["email"] == "sent"
    assert "payment paid" in emails[-1]["subject"]
    assert db.query(OrderNotificationOutbox).filter_by(order_id=order.id, status="sent").count() == 4


def test_failed_order_notifications_are_persisted_and_retried(db, client, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import order_notification_service
    from app.services.email_service import EmailService
    from app.services.sms_service import SMSService

    admin = _user(db, "outboxadmin", "admin")
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    dish = Dish(code="OUTBOX_DISH", name="Outbox Idli", is_active=True)
    db.add_all([menu, dish])
    db.flush()
    order = Order(
        daily_menu_id=menu.id,
        status="placed",
        customer_name="Outbox Customer",
        customer_email="outbox@example.com",
        customer_phone="+919876543210",
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=1, unit_price=100))
    db.commit()

    monkeypatch.setattr(order_notification_service.config, "APP_ENV", "development")
    monkeypatch.setattr(EmailService, "send_email", lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("smtp unavailable")))
    monkeypatch.setattr(SMSService, "send_message", lambda *_args: (_ for _ in ()).throw(RuntimeError("sms unavailable")))
    monkeypatch.setattr(order_notification_service.config, "SMS_CONFIGURED", True)

    response = client.post(
        f"/api/orders/{order.id}/status",
        headers=_headers(admin),
        json={"status": "preparing"},
    )
    assert response.status_code == 200
    assert response.json()["notification_delivery"] == {"email": "queued", "sms": "queued"}
    queued = db.query(OrderNotificationOutbox).filter_by(order_id=order.id).all()
    assert len(queued) == 2
    assert all(row.status == "pending" and row.attempts == 1 for row in queued)

    for row in queued:
        row.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    delivered = []
    monkeypatch.setattr(EmailService, "send_email", lambda **kwargs: delivered.append(("email", kwargs["recipient"])))
    monkeypatch.setattr(SMSService, "send_message", lambda phone, _body: delivered.append(("sms", phone)))

    result = order_notification_service.dispatch_due_order_notifications(db)
    assert result == {"claimed": 2, "sent": 2, "retrying": 0, "failed": 0}
    assert {row.status for row in queued} == {"sent"}
    assert {channel for channel, _recipient in delivered} == {"email", "sms"}
