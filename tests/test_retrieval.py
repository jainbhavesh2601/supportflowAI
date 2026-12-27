from sqlalchemy.dialects import postgresql

from app.config import get_settings
from app.retrieval import retrieve_chunks


def test_postgres_query_filters_both_tenant_columns(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "768")
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()

    class Result:
        def all(self):
            return []

    class CaptureSession:
        def execute(self, statement):
            self.statement = statement
            return Result()

    session = CaptureSession()
    assert retrieve_chunks(session, "tenant-id", [0.1] * 768) == []
    compiled = session.statement.compile(dialect=postgresql.dialect())
    query = str(compiled)
    assert "document_chunks.organization_id" in query
    assert "documents.organization_id" in query
    assert "document_chunks.embedding_768" in query
    assert "document_chunks.embedding_model" in query
    assert "<=>" in query
    assert "tenant-id" in compiled.params.values()
    assert "nomic-embed-text" in compiled.params.values()
    get_settings.cache_clear()
