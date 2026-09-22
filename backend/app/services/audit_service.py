import json

from sqlalchemy.orm import Session

from backend.app.models.audit import AuditLog


class AuditService:
    """Service layer for recording action audit logs."""

    @staticmethod
    def write_log(
        db: Session,
        *,
        action: str,
        entity_type: str,
        entity_id: int,
        actor_user_id: int | None = None,
        details: dict | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=json.dumps(details or {}, default=str),
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry
