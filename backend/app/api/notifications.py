from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.notification_service import NotificationService

router = APIRouter()


@router.get("/")
def list_notifications(db: Session = Depends(get_db), _: object = Depends(require_permission("notifications"))):
    return {"notifications": NotificationService.list_notifications(db)}


@router.post("/mark-read")
def mark_read(notification_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("notifications"))):
    notification = db.query(__import__("backend.app.models.notification", fromlist=["Notification"]).Notification).filter(__import__("backend.app.models.notification", fromlist=["Notification"]).Notification.id == notification_id).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.commit()
    return {"message": "Notification marked as read", "notification_id": notification_id}
