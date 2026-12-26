from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk


def retrieve_chunks(db: Session, organization_id: str, vector: list[float], limit: int = 5):
    statement = (
        select(DocumentChunk, Document.filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == organization_id,
            Document.organization_id == organization_id,
            Document.status == "ready",
        )
        .order_by(DocumentChunk.embedding.cosine_distance(vector))
        .limit(limit)
    )
    return db.execute(statement).all()
