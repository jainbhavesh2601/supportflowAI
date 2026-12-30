from pathlib import PurePath
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from kombu.exceptions import OperationalError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, load_only

from app.api.tickets import ticket_editor
from app.audit import record
from app.db import get_db
from app.extraction import MAX_BYTES
from app.models import Document, User
from app.schemas import DocumentOut, DocumentPage
from app.security import current_user

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=DocumentPage)
def list_documents(
    document_status: Literal["queued", "processing", "ready", "failed"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conditions = [Document.organization_id == user.organization_id]
    if document_status:
        conditions.append(Document.status == document_status)
    total = db.scalar(select(func.count()).select_from(Document).where(*conditions))
    items = db.scalars(
        select(Document)
        .options(
            load_only(
                Document.id,
                Document.filename,
                Document.status,
                Document.error,
                Document.queued_at,
                Document.processing_started_at,
                Document.created_at,
            )
        )
        .where(*conditions)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return DocumentPage(items=items, total=total, limit=limit, offset=offset)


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
    db.flush()
    record(db, user, "document.uploaded", "document", document.id)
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
