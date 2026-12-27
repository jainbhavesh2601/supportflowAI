import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai import embed_texts, generate_answer
from app.api.tickets import ticket_editor
from app.db import get_db
from app.models import Ticket, User
from app.retrieval import retrieve_chunks
from app.schemas import AnswerOut, Citation

router = APIRouter(prefix="/tickets", tags=["answers"])


@router.post("/{ticket_id}/draft-answer", response_model=AnswerOut)
def draft_answer(
    ticket_id: str, user: User = Depends(ticket_editor), db: Session = Depends(get_db)
):
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.organization_id == user.organization_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    question = f"{ticket.title}\n\n{ticket.description}"
    try:
        vector = embed_texts([question])[0]
        rows = retrieve_chunks(db, user.organization_id, vector)
        if not rows:
            raise HTTPException(
                status_code=422, detail="No documentation available for this ticket"
            )
        sources = [{"id": chunk.id, "content": chunk.content} for chunk, _ in rows]
        answer = generate_answer(question, sources)
    except (httpx.HTTPError, RuntimeError, ValueError, SQLAlchemyError):
        raise HTTPException(status_code=502, detail="Unable to generate a grounded draft") from None
    citation_ids = set(answer.citations)
    citations = [
        Citation(
            document_id=chunk.document_id,
            chunk_id=chunk.id,
            filename=filename,
            page=chunk.page,
            position=chunk.position,
        )
        for chunk, filename in rows
        if chunk.id in citation_ids
    ]
    return AnswerOut(answer=answer.answer, citations=citations)
