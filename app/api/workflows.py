from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.analysis import tenant_ticket
from app.api.members import administrator
from app.api.tickets import ticket_editor
from app.config import get_settings
from app.db import get_db
from app.models import SupportWorkflow, User, WorkflowEvent
from app.schemas import WorkflowEventOut, WorkflowOut, WorkflowReview
from app.security import current_user
from app.workflow_tasks import add_event

router = APIRouter(prefix="/tickets", tags=["controlled workflows"])
queue_router = APIRouter(prefix="/workflows", tags=["controlled workflows"])


@queue_router.get("/escalations", response_model=list[WorkflowOut])
def list_escalations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(SupportWorkflow)
        .where(
            SupportWorkflow.organization_id == user.organization_id,
            SupportWorkflow.status == "awaiting_review",
            SupportWorkflow.escalated.is_(True),
        )
        .order_by(SupportWorkflow.created_at.asc(), SupportWorkflow.id.asc())
        .offset(offset)
        .limit(limit)
    ).all()


def owned_workflow(db: Session, ticket_id: str, workflow_id: str, user: User) -> SupportWorkflow:
    workflow = db.scalar(
        select(SupportWorkflow).where(
            SupportWorkflow.id == workflow_id,
            SupportWorkflow.ticket_id == ticket_id,
            SupportWorkflow.organization_id == user.organization_id,
        )
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow


@router.post(
    "/{ticket_id}/workflows", response_model=WorkflowOut, status_code=status.HTTP_202_ACCEPTED
)
def start_workflow(
    ticket_id: str, user: User = Depends(ticket_editor), db: Session = Depends(get_db)
):
    ticket = tenant_ticket(db, ticket_id, user)
    settings = get_settings()
    if not all(
        (settings.ai_base_url, settings.ai_api_key, settings.answer_model, settings.embedding_model)
    ):
        raise HTTPException(status_code=503, detail="AI provider is not configured")
    workflow = SupportWorkflow(
        organization_id=user.organization_id,
        ticket_id=ticket.id,
        requested_by_id=user.id,
        ticket_title=ticket.title,
        ticket_description=ticket.description,
        answer_model=settings.answer_model,
        embedding_model=settings.embedding_model,
        embedding_dimensions=settings.embedding_dimensions,
        escalate_high_priority=settings.escalate_high_priority,
        escalate_negative_sentiment=settings.escalate_negative_sentiment,
    )
    db.add(workflow)
    db.flush()
    add_event(db, workflow, "created", user.id)
    db.commit()
    db.refresh(workflow)
    try:
        from app.worker import workflow_task

        workflow_task.delay(workflow.id)
    except (OperationalError, OSError):
        failed = db.scalar(
            update(SupportWorkflow)
            .where(SupportWorkflow.id == workflow.id, SupportWorkflow.status == "queued")
            .values(status="failed", error="Unable to queue workflow")
            .returning(SupportWorkflow.id)
        )
        add_event(db, workflow, "queue_failed" if failed else "publish_uncertain", user.id)
        db.commit()
        raise HTTPException(
            status_code=503,
            detail={"message": "Unable to confirm workflow queueing", "job_id": workflow.id},
        ) from None
    return workflow


@router.get("/{ticket_id}/workflows", response_model=list[WorkflowOut])
def list_workflows(
    ticket_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    tenant_ticket(db, ticket_id, user)
    return db.scalars(
        select(SupportWorkflow)
        .where(
            SupportWorkflow.ticket_id == ticket_id,
            SupportWorkflow.organization_id == user.organization_id,
        )
        .order_by(SupportWorkflow.created_at.desc(), SupportWorkflow.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()


@router.get("/{ticket_id}/workflows/{workflow_id}", response_model=WorkflowOut)
def get_workflow(
    ticket_id: str,
    workflow_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return owned_workflow(db, ticket_id, workflow_id, user)


@router.post("/{ticket_id}/workflows/{workflow_id}/review", response_model=WorkflowOut)
def review_workflow(
    ticket_id: str,
    workflow_id: str,
    data: WorkflowReview,
    user: User = Depends(ticket_editor),
    db: Session = Depends(get_db),
):
    workflow = owned_workflow(db, ticket_id, workflow_id, user)
    if workflow.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="Workflow is not awaiting review")
    if workflow.escalation_reasons and user.role != "admin":
        raise HTTPException(
            status_code=403, detail="Escalated workflows require administrator review"
        )
    reviewed_answer = data.edited_answer or workflow.generated_answer
    if data.decision == "approve" and not reviewed_answer:
        raise HTTPException(status_code=422, detail="An answer is required for approval")
    new_status = "approved" if data.decision == "approve" else "rejected"
    changed = db.scalar(
        update(SupportWorkflow)
        .where(
            SupportWorkflow.id == workflow.id,
            SupportWorkflow.organization_id == user.organization_id,
            SupportWorkflow.status == "awaiting_review",
        )
        .values(
            status=new_status,
            reviewed_answer=reviewed_answer if data.decision == "approve" else None,
            review_reason=data.reason,
            reviewed_by_id=user.id,
            reviewed_at=datetime.now(UTC),
        )
        .returning(SupportWorkflow.id)
    )
    if changed is None:
        raise HTTPException(status_code=409, detail="Workflow was already reviewed")
    add_event(db, workflow, new_status, user.id)
    db.commit()
    db.refresh(workflow)
    return workflow


@router.get("/{ticket_id}/workflows/{workflow_id}/events", response_model=list[WorkflowEventOut])
def list_workflow_events(
    ticket_id: str,
    workflow_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    owned_workflow(db, ticket_id, workflow_id, user)
    return db.scalars(
        select(WorkflowEvent)
        .where(
            WorkflowEvent.workflow_id == workflow_id,
            WorkflowEvent.organization_id == user.organization_id,
        )
        .order_by(WorkflowEvent.created_at.asc(), WorkflowEvent.id.asc())
        .offset(offset)
        .limit(limit)
    ).all()
