import base64
import hashlib
import hmac
import struct
import time
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

from app.core.security import create_access_token, hash_password
from app.models.audit import AuditLog
from app.models.customer_profile import CustomerProfile
from app.models.menu import DailyMenu
from app.models.order import Order
from app.models.order_notification import OrderNotificationOutbox
from app.models.role import Role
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
        mobile_number=f"+1555{sum(map(ord, username)) % 10000000:07d}",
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


def _daily_menu(db) -> DailyMenu:
    menu = DailyMenu(service_date=date.today(), meal_service="lunch", status="published")
    db.add(menu)
    db.flush()
    return menu


def _totp_code(secret: str, timestamp: int | None = None) -> str:
    value = int(time.time()) if timestamp is None else timestamp
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", value // 30), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def test_zero_gst_receipt_and_refund_keep_zero_rate(db, client):
    from app.models.dish import Dish
    from app.models.order import OrderItem
    from app.services.invoice_service import render_order_invoice

    dish = Dish(code="GST_ZERO_ITEM", name="GST zero item", is_active=True)
    db.add(dish)
    db.flush()
    customer = _user(db, "gstzerocustomer", "customer")
    menu = _daily_menu(db)
    order = Order(
        daily_menu_id=menu.id,
        user_id=customer.id,
        status="placed",
        customer_name="Tax Customer",
        customer_email="tax@example.com",
        delivery_address="1 Market Road",
        delivery_fee=10,
        other_fees=5,
        gst_rate_percent=0,
        payment_status="paid",
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish.id, quantity=2, unit_price=100))
    db.commit()

    invoice = render_order_invoice(order)
    assert "GST (0.00%)" in invoice
    assert "INR 0.00" in invoice
    assert "INR 215.00" in invoice

    cancelled = client.post(
        f"/api/orders/mine/{order.id}/cancel",
        headers=_headers(customer),
        json={"reason": "Changed plans"},
    )
    assert cancelled.status_code == 200
    db.refresh(order)
    assert order.refund_amount == 215


def test_order_notification_channel_preferences_are_honored(db, client, monkeypatch):
    from app.services import order_notification_service

    customer = _user(db, "preferencecustomer", "customer")
    profile = CustomerProfile(
        user_id=customer.id,
        order_email_notifications=False,
        order_sms_notifications=True,
    )
    menu = _daily_menu(db)
    order = Order(
        daily_menu_id=menu.id,
        user_id=customer.id,
        customer_name=customer.full_name,
        customer_email=customer.email,
        customer_phone=customer.mobile_number,
        status="placed",
    )
    db.add_all([profile, order])
    db.commit()
    update = client.put(
        "/api/customer/profile",
        headers=_headers(customer),
        json={"full_name": customer.full_name, "communication_preferences": "contact by email"},
    )
    assert update.status_code == 200
    db.refresh(profile)
    assert profile.order_email_notifications is False
    assert profile.order_sms_notifications is True
    monkeypatch.setattr(order_notification_service.config, "APP_ENV", "development")

    ids, delivery = order_notification_service.enqueue_order_notifications(db, order, "preparing")
    db.commit()

    rows = db.query(OrderNotificationOutbox).filter(OrderNotificationOutbox.id.in_(ids)).all()
    assert delivery == {"email": "disabled", "sms": "queued"}
    assert [row.channel for row in rows] == ["sms"]


def test_admin_can_inspect_and_retry_only_failed_order_messages(db, client):
    admin = _user(db, "outboxadminapi", "admin")
    staff = _user(db, "outboxstaffapi", "staff")
    menu = _daily_menu(db)
    order = Order(daily_menu_id=menu.id, status="placed", customer_name="Outbox Customer")
    db.add(order)
    db.flush()
    row = OrderNotificationOutbox(
        order_id=order.id,
        channel="email",
        recipient="customer@example.com",
        subject="Order update",
        body="Order #1: delivered",
        status="failed",
        attempts=8,
        next_attempt_at=datetime.now(timezone.utc),
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()

    denied = client.get("/api/notifications/order-outbox", headers=_headers(staff))
    assert denied.status_code == 403
    listed = client.get(
        "/api/notifications/order-outbox?status=failed",
        headers=_headers(admin),
    )
    assert listed.status_code == 200
    message = listed.json()["notifications"][0]
    assert message["recipient"] == "c***@example.com"
    assert message["body_preview"] == "Order #1: delivered"

    retried = client.post(
        f"/api/notifications/order-outbox/{row.id}/retry",
        headers=_headers(admin),
    )
    assert retried.status_code == 200
    db.refresh(row)
    assert row.status == "pending"
    assert row.attempts == 0
    assert db.query(AuditLog).filter_by(action="order_notification_manual_retry", entity_id=row.id).count() == 1
    assert client.post(
        f"/api/notifications/order-outbox/{row.id}/retry",
        headers=_headers(admin),
    ).status_code == 409


def test_password_reset_is_generic_one_time_and_revokes_sessions(db, client, monkeypatch):
    from app.services.email_service import EmailService

    customer = _user(db, "resetcustomer", "customer")
    sent = []
    monkeypatch.setattr(EmailService, "is_configured", lambda: True)
    monkeypatch.setattr(EmailService, "send_email", lambda **kwargs: sent.append(kwargs))
    known = client.post(
        "/api/auth/password-reset/request",
        json={"email": customer.email},
    )
    unknown = client.post(
        "/api/auth/password-reset/request",
        json={"email": "no-account@example.com"},
    )
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert len(sent) == 1
    reset_link = sent[0]["body"].splitlines()[1]
    token = parse_qs(urlparse(reset_link).fragment)["reset_token"][0]
    stale_headers = _headers(customer)

    weak_password = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "weak"},
    )
    assert weak_password.status_code == 422
    reset = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "NewResetPass!456"},
    )
    assert reset.status_code == 200, reset.text
    assert client.get("/api/customer/profile", headers=stale_headers).status_code == 401
    reused = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "AnotherResetPass!789"},
    )
    assert reused.status_code == 400
    login = client.post(
        "/api/auth/login",
        json={"username": customer.username, "password": "NewResetPass!456"},
    )
    assert login.status_code == 200
    client.cookies.clear()

    expired_link_request = client.post(
        "/api/auth/password-reset/request",
        json={"email": customer.email},
    )
    assert expired_link_request.status_code == 200
    expired_token = parse_qs(urlparse(sent[-1]["body"].splitlines()[1]).fragment)["reset_token"][0]
    from app.models.user import PasswordResetToken

    row = db.query(PasswordResetToken).filter_by(
        token_hash=hashlib.sha256(expired_token.encode()).hexdigest()
    ).one()
    row.expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
    db.commit()
    from app.api.auth import password_reset_identity_limiter, password_reset_ip_limiter

    password_reset_identity_limiter.clear()
    password_reset_ip_limiter.clear()
    expired = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": expired_token, "new_password": "ExpiredResetPass!123"},
    )
    assert expired.status_code == 400


def test_new_support_ticket_emails_ticket_authorized_admins(db, client, monkeypatch):
    import app.api.support as support_api
    from app.services.email_service import EmailService

    customer = _user(db, "ticketemailcustomer", "customer")
    admin = _user(db, "ticketemailadmin", "admin")
    deliveries = []
    monkeypatch.setattr(support_api, "APP_ENV", "development")
    monkeypatch.setattr(EmailService, "is_configured", lambda: True)
    monkeypatch.setattr(EmailService, "send_email", lambda **kwargs: deliveries.append(kwargs))

    response = client.post(
        "/api/support/tickets",
        headers=_headers(customer),
        data={
            "subject": "Delivery arrived late",
            "category": "delivery",
            "message": "My delivery arrived later than the selected time.",
        },
    )
    assert response.status_code == 200
    assert response.json()["admin_email_status"] == "sent"
    assert [message["recipient"] for message in deliveries] == [admin.email]
    assert f"#{response.json()['ticket']['id']}" in deliveries[0]["subject"]
    assert "arrived later" not in deliveries[0]["body"]


def test_support_ticket_remains_created_when_admin_email_delivery_fails(db, client, monkeypatch):
    import app.api.support as support_api
    from app.services.email_service import EmailService

    customer = _user(db, "ticketfailurecustomer", "customer")
    _user(db, "ticketfailureadmin", "admin")
    monkeypatch.setattr(support_api, "APP_ENV", "development")
    monkeypatch.setattr(EmailService, "is_configured", lambda: True)
    monkeypatch.setattr(
        EmailService,
        "send_email",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("SMTP unavailable")),
    )

    response = client.post(
        "/api/support/tickets",
        headers=_headers(customer),
        data={
            "subject": "Unable to update delivery",
            "category": "delivery",
            "message": "I cannot update the delivery instructions.",
        },
    )
    assert response.status_code == 200
    assert response.json()["admin_email_status"] == "failed"
    assert response.json()["ticket"]["status"] == "open"


def test_admin_mfa_enrollment_challenge_and_replay_protection(db, client, monkeypatch):
    import app.api.auth as auth_api

    admin = _user(db, "mfaadmin", "admin")
    monkeypatch.setattr(auth_api, "ADMIN_MFA_REQUIRED", True)
    login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "StrongPass!123"},
    )
    assert login.status_code == 200
    assert login.json()["mfa_setup_required"] is True
    challenge = login.json()["challenge_token"]
    assert client.get(
        "/api/dashboard/summary",
        headers={"Authorization": f"Bearer {challenge}"},
    ).status_code == 401

    setup = client.post(
        "/api/auth/admin/mfa/setup-login",
        json={"challenge_token": challenge},
    )
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    from app.core.mfa import decrypt_totp_secret

    db.refresh(admin)
    assert admin.mfa_pending_secret_encrypted != secret
    assert decrypt_totp_secret(admin.mfa_pending_secret_encrypted) == secret
    code = _totp_code(secret)
    completed = client.post(
        "/api/auth/admin/mfa/confirm-login",
        json={"challenge_token": challenge, "code": code},
    )
    assert completed.status_code == 200, completed.text
    assert len(completed.json()["recovery_codes"]) == 8
    db.refresh(admin)
    assert admin.mfa_secret_encrypted != secret
    assert decrypt_totp_secret(admin.mfa_secret_encrypted) == secret
    client.cookies.clear()
    assert client.post(
        "/api/auth/admin/mfa/confirm-login",
        json={"challenge_token": challenge, "code": code},
    ).status_code == 401

    second_login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "StrongPass!123"},
    )
    assert second_login.json()["mfa_required"] is True
    second_challenge = second_login.json()["challenge_token"]
    next_step_code = _totp_code(secret, int(time.time()) + 30)
    verified = client.post(
        "/api/auth/admin/mfa/verify-login",
        json={"challenge_token": second_challenge, "code": next_step_code},
    )
    assert verified.status_code == 200, verified.text
    client.cookies.clear()
    assert client.post(
        "/api/auth/admin/mfa/verify-login",
        json={"challenge_token": second_challenge, "code": next_step_code},
    ).status_code == 401

    third_login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "StrongPass!123"},
    )
    third_challenge = third_login.json()["challenge_token"]
    client.cookies.clear()
    replayed_code = client.post(
        "/api/auth/admin/mfa/verify-login",
        json={"challenge_token": third_challenge, "code": next_step_code},
    )
    assert replayed_code.status_code == 400

    recovery_code = completed.json()["recovery_codes"][0]
    fourth_login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "StrongPass!123"},
    )
    fourth_challenge = fourth_login.json()["challenge_token"]
    recovered = client.post(
        "/api/auth/admin/mfa/verify-login",
        json={"challenge_token": fourth_challenge, "code": recovery_code},
    )
    assert recovered.status_code == 200
    client.cookies.clear()

    fifth_login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "StrongPass!123"},
    )
    fifth_challenge = fifth_login.json()["challenge_token"]
    reused_recovery = client.post(
        "/api/auth/admin/mfa/verify-login",
        json={"challenge_token": fifth_challenge, "code": recovery_code},
    )
    assert reused_recovery.status_code == 400

    auth_api.mfa_verify_ip_limiter.clear()
    auth_api.mfa_verify_identity_limiter.clear()
    monkeypatch.setattr(auth_api, "ADMIN_MFA_REQUIRED", False)
    disabled = client.post(
        "/api/auth/admin/mfa/disable",
        headers={"Authorization": f"Bearer {recovered.json()['access_token']}"},
        json={
            "current_password": "StrongPass!123",
            "code": completed.json()["recovery_codes"][1],
        },
    )
    assert disabled.status_code == 200
    db.refresh(admin)
    assert admin.mfa_enabled is False
