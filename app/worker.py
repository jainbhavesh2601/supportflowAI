"""Background document ingestion; never execute provider calls in API requests."""

import logging

import httpx
from celery import Celery
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai import analyze_ticket, embed_texts
from app.config import get_settings
from app.db import get_engine
from app.extraction import chunk_pages, extract_pages
from app.job_leases import claim, fail, finish
from app.models import Document, DocumentChunk, SupportWorkflow, TicketAnalysis, new_id
from app.workflow_tasks import add_event, process_workflow

celery_app = Celery("supportflow", broker=get_settings().redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_routes={"supportflow.recover_stale_jobs": {"queue": "supportflow_recovery"}},
    beat_schedule={
        "recover-stale-jobs": {"task": "supportflow.recover_stale_jobs", "schedule": 60.0}
    },
)
logger = logging.getLogger(__name__)


def is_transient_error(exc: Exception) -> bool:
    return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)) or (
        isinstance(exc, httpx.HTTPStatusError)
        and (exc.response.status_code == 429 or exc.response.status_code >= 500)
    )


def ingest_document(document_id: str, attempt_id: str | None = None) -> None:
    attempt_id = attempt_id or new_id()
    with Session(get_engine()) as db:
        if not claim(db, Document, document_id, attempt_id):
            return
        db.commit()
        document = db.get(Document, document_id)
        chunks = list(chunk_pages(extract_pages(document.content, document.filename)))
        vectors = []
        settings = get_settings()
        for start in range(0, len(chunks), 32):
            vectors.extend(embed_texts([c["content"] for c in chunks[start : start + 32]]))
        if not finish(db, Document, document_id, attempt_id, status="ready", error=None):
            db.rollback()
            logger.warning("Ignored result from superseded document attempt")
            return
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
        db.commit()


@celery_app.task(bind=True, max_retries=3, name="supportflow.ingest_document")
def ingest_task(self, document_id: str):
    attempt_id = new_id()
    try:
        ingest_document(document_id, attempt_id)
    except Exception as exc:
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            owned = fail(db, Document, document_id, attempt_id, retrying, "Ingestion")
            db.commit()
        if not owned:
            logger.warning(
                "Could not record document attempt failure; ownership changed or was not acquired"
            )
            raise
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise


def analyze_ticket_record(analysis_id: str, attempt_id: str | None = None) -> None:
    attempt_id = attempt_id or new_id()
    with Session(get_engine()) as db:
        if not claim(db, TicketAnalysis, analysis_id, attempt_id):
            return
        db.commit()
        analysis = db.get(TicketAnalysis, analysis_id)
        result = analyze_ticket(analysis.ticket_title, analysis.ticket_description, analysis.model)
        if not finish(
            db,
            TicketAnalysis,
            analysis_id,
            attempt_id,
            status="complete",
            error=None,
            **result.model_dump(),
        ):
            db.rollback()
            logger.warning("Ignored result from superseded analysis attempt")
            return
        db.commit()


@celery_app.task(bind=True, max_retries=3, name="supportflow.analyze_ticket")
def analyze_task(self, analysis_id: str):
    attempt_id = new_id()
    try:
        analyze_ticket_record(analysis_id, attempt_id)
    except Exception as exc:
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            owned = fail(db, TicketAnalysis, analysis_id, attempt_id, retrying, "Analysis")
            db.commit()
        if not owned:
            logger.warning(
                "Could not record analysis attempt failure; ownership changed or was not acquired"
            )
            raise
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise


@celery_app.task(bind=True, max_retries=3, name="supportflow.run_workflow")
def workflow_task(self, workflow_id: str):
    attempt_id = new_id()
    try:
        process_workflow(workflow_id, attempt_id)
    except Exception as exc:
        retrying = is_transient_error(exc) and self.request.retries < self.max_retries
        with Session(get_engine()) as db:
            owned = fail(db, SupportWorkflow, workflow_id, attempt_id, retrying, "Workflow")
            if owned:
                workflow = db.get(SupportWorkflow, workflow_id)
                add_event(db, workflow, "retrying" if retrying else "failed")
            db.commit()
        if not owned:
            logger.warning(
                "Could not record workflow attempt failure; ownership changed or was not acquired"
            )
            raise
        if retrying:
            raise self.retry(exc=exc, countdown=2**self.request.retries * 10) from exc
        raise


@celery_app.task(name="supportflow.recover_stale_jobs")
def recover_stale_task():
    from app.auto_recovery import recover_stale_jobs

    with Session(get_engine()) as db:
        count = recover_stale_jobs(
            db, {"documents": ingest_task, "analyses": analyze_task, "workflows": workflow_task}
        )
    logger.info("Automatic recovery enqueued %d jobs", count)
