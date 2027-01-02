"""Administrator recovery of failed or stale background jobs."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from kombu.exceptions import OperationalError
from sqlalchemy import and_, case, func, literal, or_, select, update
from sqlalchemy.orm import Session

from app.api.members import administrator
from app.config import get_settings
from app.db import get_db
from app.models import Document, JobRecovery, SupportWorkflow, TicketAnalysis, User
from app.schemas import JobRecoveryOut, MonitoredJob, MonitoredJobPage
from app.workflow_tasks import add_event

router = APIRouter(prefix="/jobs", tags=["job recovery"])
JobKind = Literal["documents", "analyses", "workflows"]
MODELS = {"documents": Document, "analyses": TicketAnalysis, "workflows": SupportWorkflow}


@router.get("/{kind}", response_model=MonitoredJobPage)
def list_jobs(
    kind: JobKind,
    response: Response,
    job_status: Literal[
        "queued",
        "processing",
        "failed",
        "ready",
        "complete",
        "awaiting_review",
        "approved",
        "rejected",
    ]
    | None = Query(default=None, alias="status"),
    stale_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    model = MODELS[kind]
    threshold = get_settings().job_recovery_stale_seconds
    cutoff = datetime.now(UTC) - timedelta(seconds=threshold)
    stale = or_(
        and_(model.status == "queued", func.coalesce(model.queued_at, model.created_at) <= cutoff),
        and_(model.status == "processing", model.processing_started_at <= cutoff),
    )
    conditions = [model.organization_id == user.organization_id]
    if job_status:
        conditions.append(model.status == job_status)
    if stale_only:
        conditions.append(stale)
    total = db.scalar(select(func.count()).select_from(model).where(*conditions))
    rows = db.execute(
        select(
            model.id,
            (model.ticket_id if kind != "documents" else literal(None)).label("ticket_id"),
            model.status,
            model.created_at,
            model.queued_at,
            model.processing_started_at,
            model.error,
            model.active_attempt_id,
            case((stale, True), else_=False).label("stale"),
        )
        .where(*conditions)
        .order_by(model.created_at.desc(), model.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return MonitoredJobPage(
        items=[
            MonitoredJob(
                id=row.id,
                ticket_id=row.ticket_id,
                status=row.status,
                created_at=row.created_at,
                queued_at=row.queued_at,
                processing_started_at=row.processing_started_at,
                error=row.error,
                stale=row.stale,
                recovery_eligible=row.status == "failed"
                or (row.stale and (row.status == "queued" or row.active_attempt_id is not None)),
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
        stale_after_seconds=threshold,
    )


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
