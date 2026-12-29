from pathlib import PurePath

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from kombu.exceptions import OperationalError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.tickets import ticket_editor
from app.db import get_db
from app.extraction import MAX_BYTES
from app.models import Document, User
from app.schemas import DocumentOut
from app.security import current_user

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile = File(), user: User = Depends(ticket_editor), db: Session = Depends(get_db)
):
    filename = PurePath((file.filename or "").replace("\\", "/")).name
    if len(filename) > 255 or not filename.lower().endswith((".txt", ".pdf")):
        raise HTTPException(status_code=422, detail="Only PDF and text files are supported")
    content = await file.read(MAX_BYTES + 1)
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File is empty or exceeds the size limit")
    document = Document(organization_id=user.organization_id, filename=filename, content=content)
    db.add(document)
    db.commit()
    db.refresh(document)
    try:
        from app.worker import ingest_task

        ingest_task.delay(document.id)
    except (OperationalError, OSError):
        db.execute(
            update(Document)
            .where(Document.id == document.id, Document.status == "queued")
            .values(status="failed", error="Unable to queue ingestion")
        )
        db.commit()
        raise HTTPException(
            status_code=503,
            detail={"message": "Unable to confirm ingestion queueing", "job_id": document.id},
        ) from None
    return document


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    document = db.scalar(
        select(Document).where(
            Document.id == document_id, Document.organization_id == user.organization_id
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document
