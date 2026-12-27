from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Document, DocumentChunk


def retrieve_chunks(db: Session, organization_id: str, vector: list[float], limit: int = 5):
    settings = get_settings()
    embedding = (
        DocumentChunk.embedding_768
        if settings.embedding_dimensions == 768
        else DocumentChunk.embedding
    )
    statement = (
        select(DocumentChunk, Document.filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == organization_id,
            Document.organization_id == organization_id,
            Document.status == "ready",
            DocumentChunk.embedding_model == settings.embedding_model,
            embedding.is_not(None),
        )
        .order_by(embedding.cosine_distance(vector))
        .limit(limit)
    )
    return db.execute(statement).all()
