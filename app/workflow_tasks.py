"""Run the review-only classify, retrieve, and draft workflow."""

import logging

from sqlalchemy.orm import Session

from app.ai import analyze_ticket, embed_texts, generate_answer
from app.config import get_settings
from app.db import get_engine
from app.job_leases import claim, finish
from app.models import SupportWorkflow, WorkflowEvent, new_id
from app.retrieval import retrieve_chunks

logger = logging.getLogger(__name__)


def add_event(db: Session, workflow: SupportWorkflow, action: str, actor_id: str | None = None):
    db.add(
        WorkflowEvent(
            organization_id=workflow.organization_id,
            workflow_id=workflow.id,
            actor_id=actor_id,
            action=action,
        )
    )


def process_workflow(workflow_id: str, attempt_id: str | None = None) -> None:
    attempt_id = attempt_id or new_id()
    with Session(get_engine()) as db:
        if not claim(db, SupportWorkflow, workflow_id, attempt_id):
            return
        workflow = db.get(SupportWorkflow, workflow_id)
        add_event(db, workflow, "processing")
        db.commit()
        settings = get_settings()
        if (
            settings.answer_model != workflow.answer_model
            or settings.embedding_model != workflow.embedding_model
            or settings.embedding_dimensions != workflow.embedding_dimensions
        ):
            raise RuntimeError("Workflow model configuration changed")
        analysis = analyze_ticket(
            workflow.ticket_title, workflow.ticket_description, workflow.answer_model
        )
        question = f"{workflow.ticket_title}\n\n{workflow.ticket_description}"
        vector = embed_texts([question])[0]
        rows = retrieve_chunks(db, workflow.organization_id, vector)
        reasons = []
        if workflow.escalate_high_priority and analysis.priority in ("high", "urgent"):
            reasons.append("high_priority")
        if workflow.escalate_negative_sentiment and analysis.sentiment == "negative":
            reasons.append("negative_sentiment")
        answer = None
        citations = []
        if rows:
            sources = [{"id": chunk.id, "content": chunk.content} for chunk, _ in rows]
            generated = generate_answer(question, sources)
            answer = generated.answer
            cited = set(generated.citations)
            citations = [
                {
                    "document_id": chunk.document_id,
                    "chunk_id": chunk.id,
                    "filename": filename,
                    "page": chunk.page,
                    "position": chunk.position,
                    "excerpt": chunk.content,
                }
                for chunk, filename in rows
                if chunk.id in cited
            ]
        else:
            reasons.append("no_sources")
        if not finish(
            db,
            SupportWorkflow,
            workflow_id,
            attempt_id,
            status="awaiting_review",
            analysis=analysis.model_dump(),
            escalation_reasons=reasons,
            escalated=bool(reasons),
            generated_answer=answer,
            citations=citations,
            error=None,
        ):
            db.rollback()
            logger.warning("Ignored result from superseded workflow attempt")
            return
        add_event(db, workflow, "escalated" if reasons else "awaiting_review")
        db.commit()
