"""Background document ingestion; never execute provider calls in API requests."""

import httpx
from celery import Celery
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai import embed_texts
from app.config import get_settings
from app.db import get_engine
from app.extraction import chunk_pages, extract_pages
from app.models import Document, DocumentChunk

celery_app = Celery("supportflow", broker=get_settings().redis_url)
celery_app.conf.update(task_serializer="json", accept_content=["json"], task_ignore_result=True)


def ingest_document(document_id: str) -> None:
    with Session(get_engine()) as db:
        document = db.get(Document, document_id)
        if document is None or document.status == "ready":
            return
        document.status = "processing"
        document.error = None
        db.commit()
        chunks = list(chunk_pages(extract_pages(document.content, document.filename)))
        vectors = []
        settings = get_settings()
        for start in range(0, len(chunks), 32):
            vectors.extend(embed_texts([c["content"] for c in chunks[start : start + 32]]))
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        db.add_all(
            DocumentChunk(
                **chunk,
                embedding=vector if settings.embedding_dimensions == 1536 else None,
                embedding_768=vector if settings.embedding_dimensions == 768 else None,
                embedding_model=settings.embedding_model,
                organization_id=document.organization_id,
                document_id=document.id,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        )
        document.status = "ready"
        db.commit()


@celery_app.task(bind=True, max_retries=3, name="supportflow.ingest_document")
def ingest_task(self, document_id: str):
    try:
        ingest_document(document_id)
    except Exception as exc:
        transient = isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)) or (
            isinstance(exc, httpx.HTTPStatusError)
            and (exc.response.status_code == 429 or exc.response.status_code >= 500)
        )
        retrying = transient and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            document = db.get(Document, document_id)
            if document and document.status != "ready":
                document.status = "queued" if retrying else "failed"
                document.error = (
                    "Ingestion temporarily unavailable" if retrying else "Ingestion failed"
                )
                db.commit()
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise
