"""Minimal transactional audit records; never store customer content or secrets."""

from sqlalchemy.orm import Session

from app.models import AuditEvent, User


def record(db: Session, actor: User, action: str, resource_type: str, resource_id: str) -> None:
    db.add(
        AuditEvent(
            organization_id=actor.organization_id,
            actor_id=actor.id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )
