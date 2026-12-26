from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Ticket, User
from app.schemas import TicketCreate, TicketOut
from app.security import current_user

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    data: TicketCreate, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    ticket = Ticket(
        **data.model_dump(), organization_id=user.organization_id, created_by_id=user.id
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.organization_id == user.organization_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket
