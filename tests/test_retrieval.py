from sqlalchemy.dialects import postgresql

from app.retrieval import retrieve_chunks


def test_postgres_query_filters_both_tenant_columns():
    class Result:
        def all(self):
            return []

    class CaptureSession:
        def execute(self, statement):
            self.statement = statement
            return Result()

    session = CaptureSession()
    assert retrieve_chunks(session, "tenant-id", [0.1] * 1536) == []
    compiled = session.statement.compile(dialect=postgresql.dialect())
    query = str(compiled)
    assert "document_chunks.organization_id" in query
    assert "documents.organization_id" in query
    assert "<=>" in query
    assert "tenant-id" in compiled.params.values()
