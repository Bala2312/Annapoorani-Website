from fastapi.testclient import TestClient

from app.models.audit import AuditLog
from app.models.contact import ContactEnquiry
from app.models.ingredient import Ingredient
from app.models.notification import Notification
from app.models.role import Role
from app.models.user import User


def _login(client: TestClient, username: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_stock_master_update_is_atomic_and_code_is_immutable(db, client):
    role = db.query(Role).filter(Role.name == "admin").first()
    if role is None:
        role = Role(name="admin", description="Administrator")
        db.add(role)
        db.flush()
    admin = db.query(User).filter(User.username == "stockadmin").first()
    if admin is None:
        from app.core.security import hash_password
        admin = User(
            username="stockadmin",
            email="stockadmin@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="Stock Admin",
            role_id=role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(admin)
        db.flush()
    item = Ingredient(code="RICE", name="Rice", unit="kg", category="misc", current_stock=10)
    db.add(item)
    db.commit()
    headers = _login(client, "stockadmin", "StrongPass!123")

    changed = client.put(
        "/api/stock-master/RICE",
        headers=headers,
        json={"code": "RICE", "name": "White Rice", "unit": "kg", "category": "grain", "market_commodity": "Rice", "is_active": True},
    )
    assert changed.status_code == 200, changed.text
    db.expire_all()
    assert db.query(Ingredient).filter(Ingredient.code == "RICE").one().name == "White Rice"
    assert db.query(AuditLog).filter(AuditLog.action == "stock_item_updated").count() == 1

    rejected = client.put(
        "/api/stock-master/RICE",
        headers=headers,
        json={"code": "RICE2", "name": "White Rice"},
    )
    assert rejected.status_code == 400
    db.expire_all()
    assert db.query(Ingredient).filter(Ingredient.code == "RICE").one().name == "White Rice"


def test_notification_read_one_and_read_all_are_owned(db, client):
    role = db.query(Role).filter(Role.name == "staff").first()
    if role is None:
        role = Role(name="staff", description="Staff")
        db.add(role)
        db.flush()
    from app.core.security import hash_password
    user = db.query(User).filter(User.username == "notifyowner").first()
    if user is None:
        user = User(
            username="notifyowner",
            email="notifyowner@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="Notify Owner",
            role_id=role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(user)
        db.flush()
    db.add(Notification(user_id=user.id, title="One", message="One", category="info"))
    db.add(Notification(user_id=None, title="Global", message="Global", category="info"))
    db.commit()
    headers = _login(client, "notifyowner", "StrongPass!123")

    listed = client.get("/api/notifications/", headers=headers)
    assert listed.status_code == 200
    notifications = listed.json()["notifications"]
    assert all("status" in row and "is_read" in row for row in notifications)

    notification_id = notifications[0]["id"]
    read_one = client.post(f"/api/notifications/{notification_id}/read", headers=headers)
    assert read_one.status_code == 200

    read_all = client.post("/api/notifications/mark-read-all", headers=headers)
    assert read_all.status_code == 200

    db.expire_all()
    assert all(row.is_read for row in db.query(Notification).filter(Notification.user_id.in_([user.id, None])).all())


def test_contact_enquiry_is_stored_and_admin_can_review(db, client):
    public = client.post("/api/contact", json={
        "name": "Test Customer",
        "email": "customer@example.com",
        "phone": "+15550000000",
        "request_type": "Event catering",
        "message": "Please contact me about a 50-person event.",
        "website_url": "",
    })
    assert public.status_code == 200, public.text
    enquiry_id = public.json()["enquiry_id"]

    staff_role = db.query(Role).filter(Role.name == "staff").first()
    if staff_role is None:
        staff_role = Role(name="staff", description="Staff")
        db.add(staff_role)
        db.flush()
    from app.core.security import hash_password
    staff = db.query(User).filter(User.username == "contactstaff").first()
    if staff is None:
        staff = User(
            username="contactstaff",
            email="contactstaff@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="Contact Staff",
            role_id=staff_role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(staff)
        db.commit()
    staff_headers = _login(client, "contactstaff", "StrongPass!123")
    assert client.get("/api/contact", headers=staff_headers).status_code == 403

    admin_role = db.query(Role).filter(Role.name == "admin").first()
    if admin_role is None:
        admin_role = Role(name="admin", description="Administrator")
        db.add(admin_role)
        db.flush()
    admin = db.query(User).filter(User.username == "contactadmin").first()
    if admin is None:
        admin = User(
            username="contactadmin",
            email="contactadmin@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="Contact Admin",
            role_id=admin_role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(admin)
        db.commit()
    admin_headers = _login(client, "contactadmin", "StrongPass!123")
    listed = client.get("/api/contact", headers=admin_headers)
    assert listed.status_code == 200
    assert any(row["id"] == enquiry_id for row in listed.json()["enquiries"])

    reviewed = client.post(f"/api/contact/{enquiry_id}/review", headers=admin_headers)
    assert reviewed.status_code == 200
    db.expire_all()
    assert db.query(ContactEnquiry).filter(ContactEnquiry.id == enquiry_id).one().status == "reviewed"


def test_admin_account_provisioning_requires_official_email_otp(db, client, monkeypatch):
    admin_role = db.query(Role).filter(Role.name == "admin").first()
    if admin_role is None:
        admin_role = Role(name="admin", description="Administrator")
        db.add(admin_role)
        db.flush()
    from app.core.security import hash_password
    admin = db.query(User).filter(User.username == "otpadmin").first()
    if admin is None:
        admin = User(
            username="otpadmin",
            email="otpadmin@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="OTP Admin",
            role_id=admin_role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(admin)
        db.commit()
    headers = _login(client, "otpadmin", "StrongPass!123")

    monkeypatch.setattr(
        "app.services.email_service.EmailService.send_otp",
        lambda db, email: {"status": "sent", "provider": "smtp"},
    )
    request = client.post("/api/auth/admin/request-otp", headers=headers)
    assert request.status_code == 200
    assert "email" in request.json()["channels"]
    assert request.json()["email"] == "sriannapoorani.vegdelight@gmail.com"

    monkeypatch.setattr(
        "app.services.email_service.EmailService.verify_otp",
        lambda db, email, otp: otp == "123456",
    )
    provision = client.post(
        "/api/auth/admin/provision",
        headers=headers,
        json={
            "username": "newstaff",
            "full_name": "New Staff",
            "mobile_number": "+15550000888",
            "email": "newstaff@example.com",
            "password": "StrongPass!123",
            "role": "staff",
            "email_otp": "123456",
        },
    )
    assert provision.status_code == 200, provision.text
    db.expire_all()
    created = db.query(User).filter(User.username == "newstaff").one()
    assert created.role.name == "staff"


def test_admin_settings_and_policy_persistence(db, client):
    role = db.query(Role).filter(Role.name == "admin").first()
    if role is None:
        role = Role(name="admin", description="Administrator")
        db.add(role)
        db.flush()
    from app.core.security import hash_password
    admin = db.query(User).filter(User.username == "policyadmin").first()
    if admin is None:
        admin = User(
            username="policyadmin",
            email="policyadmin@example.com",
            password_hash=hash_password("StrongPass!123"),
            full_name="Policy Admin",
            role_id=role.id,
            is_active=True,
            otp_verified=True,
        )
        db.add(admin)
        db.commit()
    headers = _login(client, "policyadmin", "StrongPass!123")

    update = client.put(
        "/api/settings/operational",
        headers=headers,
        json={
            "timezone": "Asia/Kolkata",
            "cutoff": "02:30",
            "gst_rate": 5,
            "delivery_fee": 45,
            "extra_fees": {"packing_fee": 10, "service_fee": 5},
            "public_ordering_enabled": False,
        },
    )
    assert update.status_code == 200, update.text

    public = client.get("/api/settings/public")
    assert public.status_code == 200
    assert public.json()["gst_rate"] == 5
    assert public.json()["delivery_fee"] == 45

    policy = client.put(
        "/api/policies/refund",
        headers=headers,
        json={"title": "Refund Policy", "text_content": "Refund requests are reviewed within 48 hours.", "is_published": True},
    )
    assert policy.status_code == 200, policy.text
    public_policies = client.get("/api/policies")
    assert public_policies.status_code == 200
    assert any(row["slug"] == "refund" for row in public_policies.json()["policies"])
