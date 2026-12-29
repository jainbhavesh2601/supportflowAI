"""Background document ingestion; never execute provider calls in API requests."""

import httpx
from celery import Celery
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai import analyze_ticket, embed_texts
from app.config import get_settings
from app.db import get_engine
from app.extraction import chunk_pages, extract_pages
from app.models import Document, DocumentChunk, SupportWorkflow, TicketAnalysis
from app.workflow_tasks import add_event, process_workflow

celery_app = Celery("supportflow", broker=get_settings().redis_url)
celery_app.conf.update(task_serializer="json", accept_content=["json"], task_ignore_result=True)


def is_transient_error(exc: Exception) -> bool:
    return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)) or (
        isinstance(exc, httpx.HTTPStatusError)
        and (exc.response.status_code == 429 or exc.response.status_code >= 500)
    )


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
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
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


def analyze_ticket_record(analysis_id: str) -> None:
    with Session(get_engine()) as db:
        analysis = db.get(TicketAnalysis, analysis_id)
        if analysis is None or analysis.status == "complete":
            return
        analysis.status = "processing"
        analysis.error = None
        db.commit()
        result = analyze_ticket(analysis.ticket_title, analysis.ticket_description, analysis.model)
        for key, value in result.model_dump().items():
            setattr(analysis, key, value)
        analysis.status = "complete"
        db.commit()


@celery_app.task(bind=True, max_retries=3, name="supportflow.analyze_ticket")
def analyze_task(self, analysis_id: str):
    try:
        analyze_ticket_record(analysis_id)
    except Exception as exc:
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            analysis = db.get(TicketAnalysis, analysis_id)
            if analysis and analysis.status != "complete":
                analysis.status = "queued" if retrying else "failed"
                analysis.error = (
                    "Analysis temporarily unavailable" if retrying else "Analysis failed"
                )
                db.commit()
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise


@celery_app.task(bind=True, max_retries=3, name="supportflow.run_workflow")
def workflow_task(self, workflow_id: str):
    try:
        process_workflow(workflow_id)
    except Exception as exc:
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            workflow = db.get(SupportWorkflow, workflow_id)
            if workflow and workflow.status == "processing":
                workflow.status = "queued" if retrying else "failed"
                workflow.error = (
                    "Workflow temporarily unavailable" if retrying else "Workflow failed"
                )
                add_event(db, workflow, "retrying" if retrying else "failed")
                db.commit()
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise
