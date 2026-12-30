"""Recover bounded numbers of stale jobs when explicitly enabled."""

import logging
from datetime import UTC, datetime, timedelta

from kombu.exceptions import OperationalError
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Document, JobRecovery, SupportWorkflow, TicketAnalysis
from app.workflow_tasks import add_event

MODELS = {"documents": Document, "analyses": TicketAnalysis, "workflows": SupportWorkflow}
logger = logging.getLogger(__name__)


def recover_stale_jobs(db: Session, tasks: dict) -> int:
    settings = get_settings()
    if not settings.auto_recovery_enabled:
        return 0
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.job_recovery_stale_seconds)
    recovered = 0
    for kind, model in MODELS.items():
        stale = or_(
            and_(
                model.status == "queued", func.coalesce(model.queued_at, model.created_at) <= cutoff
            ),
            and_(
                model.status == "processing",
                model.active_attempt_id.is_not(None),
                model.processing_started_at <= cutoff,
            ),
        )
        attempt_count = (
            select(func.count())
            .select_from(JobRecovery)
            .where(
                JobRecovery.organization_id == model.organization_id,
                JobRecovery.kind == kind,
                JobRecovery.job_id == model.id,
                JobRecovery.trigger == "automatic",
            )
            .correlate(model)
            .scalar_subquery()
        )
        exhausted = db.scalar(
            select(func.count())
            .select_from(model)
            .where(stale, attempt_count >= settings.auto_recovery_max_attempts)
        )
        if exhausted:
            logger.warning(
                "%d stale %s jobs exhausted automatic recovery attempts", exhausted, kind
            )
        candidates = db.execute(
            select(model.id, model.organization_id, model.status)
            .where(stale, attempt_count < settings.auto_recovery_max_attempts)
            .order_by(model.created_at, model.id)
            .limit(100)
        ).all()
        for job_id, organization_id, previous_status in candidates:
            now = datetime.now(UTC)
            claimed = db.scalar(
                update(model)
                .where(model.id == job_id, model.organization_id == organization_id, stale)
                .values(
                    status="queued",
                    queued_at=now,
                    processing_started_at=None,
                    active_attempt_id=None,
                    error=None,
                )
                .returning(model.id)
            )
            if claimed is None:
                db.rollback()
                continue
            recovery = JobRecovery(
                organization_id=organization_id,
                requested_by_id=None,
                trigger="automatic",
                kind=kind,
                job_id=job_id,
                previous_status=previous_status,
            )
            db.add(recovery)
            if kind == "workflows":
                add_event(db, db.get(SupportWorkflow, job_id), "automatic_recovery_requested", None)
            db.commit()
            try:
                tasks[kind].delay(job_id)
            except (OperationalError, OSError):
                failed = db.scalar(
                    update(model)
                    .where(model.id == job_id, model.status == "queued", model.queued_at == now)
                    .values(status="failed", error="Unable to queue automatic recovery")
                    .returning(model.id)
                )
                recovery.status = "queue_failed" if failed else "publish_uncertain"
                logger.warning("Automatic recovery publication failed for %s job %s", kind, job_id)
            else:
                recovery.status = "enqueued"
                recovered += 1
            db.commit()
    return recovered
