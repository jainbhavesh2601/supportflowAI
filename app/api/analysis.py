from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.tickets import ticket_editor
from app.config import get_settings
from app.db import get_db
from app.models import Ticket, TicketAnalysis, User
from app.schemas import TicketAnalysisOut
from app.security import current_user

router = APIRouter(prefix="/tickets", tags=["ticket analysis"])


def tenant_ticket(db: Session, ticket_id: str, user: User) -> Ticket:
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.organization_id == user.organization_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


@router.post(
    "/{ticket_id}/analyses", response_model=TicketAnalysisOut, status_code=status.HTTP_202_ACCEPTED
)
def create_analysis(
    ticket_id: str, user: User = Depends(ticket_editor), db: Session = Depends(get_db)
):
    ticket = tenant_ticket(db, ticket_id, user)
    model = get_settings().answer_model
    if not model:
        raise HTTPException(status_code=503, detail="Analysis model is not configured")
    analysis = TicketAnalysis(
        organization_id=user.organization_id,
        ticket_id=ticket.id,
        requested_by_id=user.id,
        ticket_title=ticket.title,
        ticket_description=ticket.description,
        model=model,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    try:
        from app.worker import analyze_task

        analyze_task.delay(analysis.id)
    except (OperationalError, OSError):
        db.execute(
            update(TicketAnalysis)
            .where(TicketAnalysis.id == analysis.id, TicketAnalysis.status == "queued")
            .values(status="failed", error="Unable to queue analysis")
        )
        db.commit()
        raise HTTPException(
            status_code=503,
            detail={"message": "Unable to confirm analysis queueing", "job_id": analysis.id},
        ) from None
    return analysis


@router.get("/{ticket_id}/analyses", response_model=list[TicketAnalysisOut])
def list_analyses(
    ticket_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    tenant_ticket(db, ticket_id, user)
    return db.scalars(
        select(TicketAnalysis)
        .where(
            TicketAnalysis.ticket_id == ticket_id,
            TicketAnalysis.organization_id == user.organization_id,
        )
        .order_by(TicketAnalysis.created_at.desc(), TicketAnalysis.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()


@router.get("/{ticket_id}/analyses/{analysis_id}", response_model=TicketAnalysisOut)
def get_analysis(
    ticket_id: str,
    analysis_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    analysis = db.scalar(
        select(TicketAnalysis).where(
            TicketAnalysis.id == analysis_id,
            TicketAnalysis.ticket_id == ticket_id,
            TicketAnalysis.organization_id == user.organization_id,
        )
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analysis
