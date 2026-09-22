from sqlalchemy.orm import Session

from backend.app.models.notification import Notification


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
        db.commit()
        db.refresh(alert)
        return alert

    @staticmethod
    def list_notifications(db: Session):
        rows = db.query(Notification).order_by(Notification.created_at.desc()).all()
        return [{
            "id": row.id,
            "category": row.category,
            "title": row.title,
            "message": row.message,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "is_read": row.is_read,
        } for row in rows]
