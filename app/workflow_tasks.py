"""Run the review-only classify, retrieve, and draft workflow."""

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.ai import analyze_ticket, embed_texts, generate_answer
from app.config import get_settings
from app.db import get_engine
from app.models import SupportWorkflow, WorkflowEvent
from app.retrieval import retrieve_chunks


def add_event(db: Session, workflow: SupportWorkflow, action: str, actor_id: str | None = None):
    db.add(
        WorkflowEvent(
            organization_id=workflow.organization_id,
            workflow_id=workflow.id,
            actor_id=actor_id,
            action=action,
        )
    )


def process_workflow(workflow_id: str) -> None:
    with Session(get_engine()) as db:
        claimed = db.scalar(
            update(SupportWorkflow)
            .where(SupportWorkflow.id == workflow_id, SupportWorkflow.status == "queued")
            .values(status="processing", error=None)
            .returning(SupportWorkflow.id)
        )
        if claimed is None:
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
        workflow.analysis = analysis.model_dump()
        workflow.escalation_reasons = reasons
        workflow.escalated = bool(reasons)
        workflow.generated_answer = answer
        workflow.citations = citations
        workflow.status = "awaiting_review"
        add_event(db, workflow, "escalated" if reasons else "awaiting_review")
        db.commit()
