"""Administrator recovery of failed or stale background jobs."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.api.members import administrator
from app.config import get_settings
from app.db import get_db
from app.models import Document, JobRecovery, SupportWorkflow, TicketAnalysis, User
from app.schemas import JobRecoveryOut
from app.workflow_tasks import add_event

router = APIRouter(prefix="/jobs", tags=["job recovery"])
JobKind = Literal["documents", "analyses", "workflows"]
MODELS = {"documents": Document, "analyses": TicketAnalysis, "workflows": SupportWorkflow}


def tenant_job(db: Session, model, job_id: str, user: User):
    job = db.scalar(
        select(model).where(model.id == job_id, model.organization_id == user.organization_id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post(
    "/{kind}/{job_id}/retry", response_model=JobRecoveryOut, status_code=status.HTTP_202_ACCEPTED
)
def retry_job(
    kind: JobKind, job_id: str, user: User = Depends(administrator), db: Session = Depends(get_db)
):
    model = MODELS[kind]
    job = tenant_job(db, model, job_id, user)
    previous_status = job.status
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=get_settings().job_recovery_stale_seconds)
    eligible = or_(
        model.status == "failed",
        and_(model.status == "queued", func.coalesce(model.queued_at, model.created_at) <= cutoff),
        and_(
            model.status == "processing",
            model.active_attempt_id.is_not(None),
            model.processing_started_at <= cutoff,
        ),
    )
    changed = db.scalar(
        update(model)
        .where(
            model.id == job_id,
            model.organization_id == user.organization_id,
            model.status == previous_status,
            eligible,
        )
        .values(
            status="queued",
            queued_at=now,
            processing_started_at=None,
            active_attempt_id=None,
            error=None,
        )
        .returning(model.id)
    )
    if changed is None:
        raise HTTPException(status_code=409, detail="Job is not eligible for recovery")
    recovery = JobRecovery(
        organization_id=user.organization_id,
        requested_by_id=user.id,
        kind=kind,
        job_id=job_id,
        previous_status=previous_status,
    )
    db.add(recovery)
    if kind == "workflows":
        add_event(db, job, "recovery_requested", user.id)
    db.commit()
    db.refresh(recovery)
    try:
        from app.worker import analyze_task, ingest_task, workflow_task

        {"documents": ingest_task, "analyses": analyze_task, "workflows": workflow_task}[
            kind
        ].delay(job_id)
    except (OperationalError, OSError):
        failed = db.scalar(
            update(model)
            .where(
                model.id == job_id,
                model.organization_id == user.organization_id,
                model.status == "queued",
                model.queued_at == now,
            )
            .values(status="failed", error="Unable to queue recovery")
            .returning(model.id)
        )
        recovery.status = "queue_failed" if failed else "publish_uncertain"
        if kind == "workflows":
            add_event(
                db,
                job,
                "recovery_queue_failed" if failed else "recovery_publish_uncertain",
                user.id,
            )
        db.commit()
        raise HTTPException(
            status_code=503,
            detail={"message": "Unable to confirm recovery queueing", "recovery_id": recovery.id},
        ) from None
    recovery.status = "enqueued"
    db.commit()
    db.refresh(recovery)
    return recovery


@router.get("/{kind}/{job_id}/recoveries", response_model=list[JobRecoveryOut])
def list_recoveries(
    kind: JobKind,
    job_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    tenant_job(db, MODELS[kind], job_id, user)
    return db.scalars(
        select(JobRecovery)
        .where(
            JobRecovery.organization_id == user.organization_id,
            JobRecovery.kind == kind,
            JobRecovery.job_id == job_id,
        )
        .order_by(JobRecovery.created_at.desc(), JobRecovery.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
