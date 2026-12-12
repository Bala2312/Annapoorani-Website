from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.db.session import get_db
from app.models.notification import Notification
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
