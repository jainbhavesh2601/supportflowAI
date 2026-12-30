from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record
from app.db import get_db
from app.models import Ticket, User
from app.schemas import TicketCreate, TicketOut, TicketPage, TicketUpdate
from app.security import current_user

router = APIRouter(prefix="/tickets", tags=["tickets"])


def ticket_editor(user: User = Depends(current_user)) -> User:
    if user.role not in {"admin", "agent"}:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return user


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    data: TicketCreate, user: User = Depends(ticket_editor), db: Session = Depends(get_db)
):
    ticket = Ticket(
        **data.model_dump(), organization_id=user.organization_id, created_by_id=user.id
    )
    db.add(ticket)
    db.flush()
    record(db, user, "ticket.created", "ticket", ticket.id)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("", response_model=TicketPage)
def list_tickets(
    ticket_status: Literal["open", "in_progress", "closed"] | None = Query(
        default=None, alias="status"
    ),
    sort_by: Literal["created_at", "title"] = "created_at",
    direction: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conditions = [Ticket.organization_id == user.organization_id]
    if ticket_status:
        conditions.append(Ticket.status == ticket_status)
    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions))
    column = Ticket.created_at if sort_by == "created_at" else Ticket.title
    order = (
        (column.asc(), Ticket.id.asc()) if direction == "asc" else (column.desc(), Ticket.id.desc())
    )
    items = db.scalars(
        select(Ticket).where(*conditions).order_by(*order).offset(offset).limit(limit)
    ).all()
    return TicketPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.organization_id == user.organization_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(
    ticket_id: str,
    data: TicketUpdate,
    user: User = Depends(ticket_editor),
    db: Session = Depends(get_db),
):
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.organization_id == user.organization_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(ticket, key, value)
    record(db, user, "ticket.updated", "ticket", ticket.id)
    db.commit()
    db.refresh(ticket)
    return ticket
