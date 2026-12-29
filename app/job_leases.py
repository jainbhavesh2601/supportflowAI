"""Atomic ownership checks for background job attempts."""

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.orm import Session


def claim(db: Session, model, job_id: str, attempt_id: str) -> bool:
    return (
        db.scalar(
            update(model)
            .where(model.id == job_id, model.status == "queued")
            .values(
                status="processing",
                error=None,
                active_attempt_id=attempt_id,
                processing_started_at=datetime.now(UTC),
            )
            .returning(model.id)
        )
        is not None
    )


def finish(db: Session, model, job_id: str, attempt_id: str, **values) -> bool:
    return (
        db.scalar(
            update(model)
            .where(
                model.id == job_id,
                model.status == "processing",
                model.active_attempt_id == attempt_id,
            )
            .values(active_attempt_id=None, **values)
            .returning(model.id)
        )
        is not None
    )


def fail(db: Session, model, job_id: str, attempt_id: str, retrying: bool, label: str) -> bool:
    values = {
        "status": "queued" if retrying else "failed",
        "error": f"{label} temporarily unavailable" if retrying else f"{label} failed",
    }
    if retrying:
        values["queued_at"] = datetime.now(UTC)
        values["processing_started_at"] = None
    return finish(db, model, job_id, attempt_id, **values)
