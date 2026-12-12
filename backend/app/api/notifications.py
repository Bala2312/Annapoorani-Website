from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.notification import Notification
from app.models.order_notification import OrderNotificationOutbox
from app.models.user import User
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService

router = APIRouter()


@router.get("/")
def list_notifications(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _: object = Depends(require_permission("notifications")),
):
    return {"notifications": NotificationService.list_notifications(db, user_id=current_user.id)}


@router.post("/mark-read")
def mark_read(
    notification_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _: object = Depends(require_permission("notifications")),
):
    notification = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id.in_([current_user.id, None])).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.commit()
    return {"message": "Notification marked as read", "notification_id": notification_id}


@router.post("/{notification_id}/read")
def mark_read_one(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _: object = Depends(require_permission("notifications")),
):
    notification = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id.in_([current_user.id, None]),
    ).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.commit()
    return {"message": "Notification marked as read", "notification_id": notification_id}


@router.post("/mark-read-all")
def mark_read_all(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _: object = Depends(require_permission("notifications")),
):
    updated = db.query(Notification).filter(
        Notification.is_read.is_(False),
        Notification.user_id.in_([current_user.id, None]),
    ).update({Notification.is_read: True}, synchronize_session=False)
    db.commit()
    return {"message": "Notifications marked as read", "updated": int(updated)}


def _require_admin(user: User) -> None:
    if not user.role or user.role.name != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")


def _mask_recipient(value: str) -> str:
    if "@" in value:
        local, domain = value.split("@", 1)
        return f"{local[:1]}***@{domain}"
    return f"{'*' * max(0, len(value) - 4)}{value[-4:]}"


@router.get("/order-outbox")
def list_order_outbox(
    status: Literal["pending", "sending", "sent", "failed"] | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    query = db.query(OrderNotificationOutbox)
    if status:
        query = query.filter(OrderNotificationOutbox.status == status)
    total = query.count()
    rows = (
        query.order_by(OrderNotificationOutbox.created_at.desc(), OrderNotificationOutbox.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "notifications": [
            {
                "id": row.id,
                "order_id": row.order_id,
                "channel": row.channel,
                "recipient": _mask_recipient(row.recipient),
                "subject": row.subject,
                "body_preview": row.body[:240],
                "status": row.status,
                "attempts": row.attempts,
                "last_error": row.last_error,
                "created_at": row.created_at.isoformat(),
                "sent_at": row.sent_at.isoformat() if row.sent_at else None,
                "next_attempt_at": row.next_attempt_at.isoformat(),
            }
            for row in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.post("/order-outbox/{outbox_id}/retry")
def retry_order_notification(
    outbox_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    row = (
        db.query(OrderNotificationOutbox)
        .filter(OrderNotificationOutbox.id == outbox_id)
        .with_for_update()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Order notification not found.")
    if row.status != "failed":
        raise HTTPException(status_code=409, detail="Only exhausted notifications can be retried.")

    previous_attempts = row.attempts
    row.status = "pending"
    row.attempts = 0
    row.next_attempt_at = datetime.now(timezone.utc)
    row.locked_until = None
    row.last_error = None
    AuditService.write_log(
        db,
        action="order_notification_manual_retry",
        entity_type="order_notification_outbox",
        entity_id=row.id,
        actor_user_id=current_user.id,
        details={"order_id": row.order_id, "channel": row.channel, "previous_attempts": previous_attempts},
    )
    db.commit()
    return {"status": "queued", "notification_id": row.id}
