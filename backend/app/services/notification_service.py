from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.business_time import iso_utc
from app.models.notification import Notification


def visible_to(user_id: int):
    """The user's own notifications plus kitchen-wide ones (no user, e.g. stock shortages)."""
    return or_(Notification.user_id == user_id, Notification.user_id.is_(None))


class NotificationService:
    """Service layer for alert notifications."""

    @staticmethod
    def create_alert(
        db: Session,
        *,
        message: str,
        category: str = "info",
        title: str = "",
        entity_type: str = "",
        entity_id: int = 0,
        user_id: int | None = None,
        commit: bool = True,
    ) -> Notification:
        alert = Notification(
            user_id=user_id,
            category=category,
            title=title or "Operational Alert",
            message=message,
            entity_type=entity_type,
            entity_id=entity_id,
        )
        db.add(alert)
        db.flush()
        if commit:
            db.commit()
        db.refresh(alert)
        return alert

    @staticmethod
    def list_notifications(db: Session, user_id: int | None = None):
        query = db.query(Notification)
        if user_id is not None:
            query = query.filter(visible_to(user_id))
        rows = query.order_by(Notification.created_at.desc()).all()
        return [{
            "id": row.id,
            "category": row.category,
            "title": row.title,
            "message": row.message,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "is_read": row.is_read,
            "status": "read" if row.is_read else "unread",
            "created_at": iso_utc(row.created_at),
        } for row in rows]
