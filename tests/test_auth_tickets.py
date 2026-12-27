from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.models import Organization


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "1536")
    monkeypatch.setenv("ANSWER_MODEL", "test-answer-model")
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def db_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = db_override
    with TestClient(app) as test_client:
        yield test_client, engine
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()


def register_and_login(client, email):
    payload = {"organization": email, "email": email, "password": "a-secure-password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_ticket_tenant_isolation_and_authentication(client):
    api, _ = client
    first = register_and_login(api, "one@example.com")
    second = register_and_login(api, "two@example.com")
    payload = {"title": "Help", "description": "My issue"}
    assert api.post("/api/v1/tickets", json=payload).status_code == 401
    created = api.post("/api/v1/tickets", json=payload, headers=first)
    assert created.status_code == 201
    url = f"/api/v1/tickets/{created.json()['id']}"
    assert api.get(url, headers=first).status_code == 200
    assert api.get(url, headers=second).status_code == 404
    assert api.get(url, headers={"Authorization": "Bearer invalid"}).status_code == 401
    expired = jwt.encode(
        {
            "sub": "someone",
            "iat": datetime.now(UTC) - timedelta(hours=2),
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        "test-only-secret-at-least-32-characters",
        algorithm="HS256",
    )
    assert api.get(url, headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_ticket_listing_filters_sorting_pagination_and_updates(client):
    api, _ = client
    first = register_and_login(api, "first@example.com")
    second = register_and_login(api, "second@example.com")
    ids = {}
    for title in ("Zulu", "Alpha", "Middle"):
        response = api.post(
            "/api/v1/tickets", json={"title": title, "description": "Details"}, headers=first
        )
        assert response.status_code == 201
        ids[title] = response.json()["id"]
    api.post("/api/v1/tickets", json={"title": "Other", "description": "Private"}, headers=second)
    url = f"/api/v1/tickets/{ids['Middle']}"
    assert api.patch(url, json={"status": "closed"}, headers=second).status_code == 404
    assert api.patch(url, json={"status": "closed"}, headers=first).json()["status"] == "closed"
    page = api.get(
        "/api/v1/tickets?sort_by=title&direction=asc&limit=1&offset=1", headers=first
    ).json()
    assert page["total"] == 3
    assert [item["title"] for item in page["items"]] == ["Middle"]
    closed = api.get("/api/v1/tickets?status=closed", headers=first).json()
    assert closed["total"] == 1 and closed["items"][0]["id"] == ids["Middle"]
    for payload in ({}, {"title": None}, {"status": "bad"}, {"organization_id": "other"}):
        assert api.patch(url, json=payload, headers=first).status_code == 422
    assert api.get("/api/v1/tickets?limit=101", headers=first).status_code == 422


def test_viewer_cannot_write_tickets(client):
    from app.models import User

    api, engine = client
    auth = register_and_login(api, "viewer@example.com")
    created = api.post(
        "/api/v1/tickets", json={"title": "Help", "description": "Details"}, headers=auth
    )
    ticket_id = created.json()["id"]
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == "viewer@example.com"))
        user.role = "viewer"
        db.commit()
    assert api.get(f"/api/v1/tickets/{ticket_id}", headers=auth).status_code == 200
    assert api.post(f"/api/v1/tickets/{ticket_id}/analyses", headers=auth).status_code == 403
    assert api.post(f"/api/v1/tickets/{ticket_id}/draft-answer", headers=auth).status_code == 403
    assert (
        api.post(
            "/api/v1/documents", files={"file": ("guide.txt", b"text")}, headers=auth
        ).status_code
        == 403
    )
    assert (
        api.post(
            "/api/v1/tickets", json={"title": "No", "description": "No"}, headers=auth
        ).status_code
        == 403
    )
    assert (
        api.patch(
            f"/api/v1/tickets/{ticket_id}", json={"status": "closed"}, headers=auth
        ).status_code
        == 403
    )


def test_validation_duplicate_registration_and_login(client):
    api, engine = client
    register_and_login(api, "one@example.com")
    duplicate = {
        "organization": "Other",
        "email": "ONE@example.com",
        "password": "a-secure-password",
    }
    assert api.post("/api/v1/auth/register", json=duplicate).status_code == 409
    with Session(engine) as db:
        assert len(db.scalars(select(Organization)).all()) == 1
    assert (
        api.post(
            "/api/v1/auth/login", json={"email": "one@example.com", "password": "wrong"}
        ).status_code
        == 401
    )
    assert api.post("/api/v1/auth/register", json={**duplicate, "email": "bad"}).status_code == 422


def test_invitation_and_role_management(client):
    from app.models import Invitation

    api, engine = client
    admin = register_and_login(api, "admin@example.com")
    other = register_and_login(api, "other@example.com")
    invite = api.post(
        "/api/v1/organization/invitations",
        json={"email": "Member@Example.com", "role": "viewer"},
        headers=admin,
    )
    assert invite.status_code == 201 and invite.headers["cache-control"] == "no-store"
    token = invite.json()["token"]
    with Session(engine) as db:
        stored = db.scalars(select(Invitation)).one()
        assert token != stored.token_hash and token not in stored.token_hash
    payload = {"token": token, "password": "member-password-123"}
    accepted = api.post("/api/v1/invitations/accept", json=payload)
    assert accepted.status_code == 201 and accepted.json()["role"] == "viewer"
    assert api.post("/api/v1/invitations/accept", json=payload).status_code == 400
    login = api.post(
        "/api/v1/auth/login",
        json={"email": "member@example.com", "password": "member-password-123"},
    )
    assert login.status_code == 200
    member_auth = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert api.get("/api/v1/organization/members", headers=member_auth).status_code == 403
    assert len(api.get("/api/v1/organization/members", headers=admin).json()) == 2
    member_id = accepted.json()["id"]
    assert (
        api.patch(
            "/api/v1/organization/members/" + member_id, json={"role": "agent"}, headers=other
        ).status_code
        == 404
    )
    assert (
        api.patch(
            "/api/v1/organization/members/" + member_id, json={"role": "agent"}, headers=admin
        ).status_code
        == 200
    )
    assert (
        api.post(
            "/api/v1/tickets", json={"title": "Help", "description": "Issue"}, headers=member_auth
        ).status_code
        == 201
    )
    members = api.get("/api/v1/organization/members", headers=admin).json()
    admin_id = next(member["id"] for member in members if member["role"] == "admin")
    assert (
        api.patch(
            "/api/v1/organization/members/" + admin_id, json={"role": "viewer"}, headers=admin
        ).status_code
        == 403
    )


def test_expired_invitation_cannot_be_accepted(client):
    from app.models import Invitation

    api, engine = client
    admin = register_and_login(api, "admin@example.com")
    invite = api.post(
        "/api/v1/organization/invitations",
        json={"email": "member@example.com", "role": "agent"},
        headers=admin,
    )
    with Session(engine) as db:
        invitation = db.scalars(select(Invitation)).one()
        invitation.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        api.post(
            "/api/v1/invitations/accept",
            json={"token": invite.json()["token"], "password": "member-password-123"},
        ).status_code
        == 400
    )


def test_ticket_analysis_queue_snapshot_history_and_tenant_isolation(client, monkeypatch):
    from app import worker
    from app.ai import TicketAnalysisResult

    api, engine = client
    first = register_and_login(api, "first@example.com")
    second = register_and_login(api, "second@example.com")
    ticket = api.post(
        "/api/v1/tickets",
        json={"title": "Billing issue", "description": "Charged twice"},
        headers=first,
    ).json()
    queued = []
    monkeypatch.setattr(worker.analyze_task, "delay", lambda job_id: queued.append(job_id))
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    observed = []

    def analyze(title, description, model):
        observed.append((title, description, model))
        return TicketAnalysisResult(
            category="billing", priority="high", sentiment="negative", summary="Charged twice"
        )

    monkeypatch.setattr(worker, "analyze_ticket", analyze)
    base = f"/api/v1/tickets/{ticket['id']}/analyses"
    assert api.post(base, headers=second).status_code == 404
    response = api.post(base, headers=first)
    assert response.status_code == 202 and response.json()["status"] == "queued"
    job_id = response.json()["id"]
    assert queued == [job_id]
    assert (
        api.patch(
            f"/api/v1/tickets/{ticket['id']}", json={"title": "Changed"}, headers=first
        ).status_code
        == 200
    )
    worker.analyze_ticket_record(job_id)
    result = api.get(base + "/" + job_id, headers=first).json()
    assert result["status"] == "complete" and result["category"] == "billing"
    assert observed == [("Billing issue", "Charged twice", "test-answer-model")]
    assert len(api.get(base, headers=first).json()) == 1
    assert api.get(base + "/" + job_id, headers=second).status_code == 404
    assert api.get(base, headers=second).status_code == 404


def test_ticket_analysis_failure_is_recorded(client, monkeypatch):
    from app import worker

    api, engine = client
    auth = register_and_login(api, "first@example.com")
    ticket = api.post(
        "/api/v1/tickets", json={"title": "Help", "description": "Details"}, headers=auth
    ).json()
    base = f"/api/v1/tickets/{ticket['id']}/analyses"
    monkeypatch.setattr(worker.analyze_task, "delay", lambda _: None)
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    response = api.post(base, headers=auth)
    analysis_id = response.json()["id"]

    def invalid(*_):
        raise ValueError("invalid model output")

    monkeypatch.setattr(worker, "analyze_ticket", invalid)
    result = worker.analyze_task.apply(args=[analysis_id], throw=False)
    assert result.failed()
    status_response = api.get(base + "/" + analysis_id, headers=auth).json()
    assert status_response["status"] == "failed"
    assert status_response["category"] is None


def test_ticket_analysis_retry_and_queue_failure(client, monkeypatch):
    import httpx

    from app import worker
    from app.ai import TicketAnalysisResult

    api, engine = client
    auth = register_and_login(api, "first@example.com")
    ticket = api.post(
        "/api/v1/tickets", json={"title": "Help", "description": "Details"}, headers=auth
    ).json()
    base = f"/api/v1/tickets/{ticket['id']}/analyses"
    monkeypatch.setattr(worker.analyze_task, "delay", lambda _: None)
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    analysis_id = api.post(base, headers=auth).json()["id"]
    attempts = []

    def flaky(*_):
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ConnectError("temporary")
        return TicketAnalysisResult(
            category="other", priority="low", sentiment="neutral", summary="Help"
        )

    monkeypatch.setattr(worker, "analyze_ticket", flaky)
    worker.analyze_task.apply(args=[analysis_id]).get(propagate=True)
    assert len(attempts) == 2
    assert api.get(base + "/" + analysis_id, headers=auth).json()["status"] == "complete"

    def unavailable(_):
        raise OSError("queue unavailable")

    monkeypatch.setattr(worker.analyze_task, "delay", unavailable)
    assert api.post(base, headers=auth).status_code == 503
    history = api.get(base, headers=auth).json()
    assert any(
        item["status"] == "failed" and item["error"] == "Unable to queue analysis"
        for item in history
    )


def test_upload_worker_and_tenant_isolation(client, monkeypatch):
    from app import worker
    from app.models import DocumentChunk

    api, engine = client
    first = register_and_login(api, "one@example.com")
    second = register_and_login(api, "two@example.com")
    queued = []
    monkeypatch.setattr(worker.ingest_task, "delay", lambda document_id: queued.append(document_id))
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    monkeypatch.setattr(worker, "embed_texts", lambda texts: [[0.1] * 1536 for _ in texts])
    response = api.post(
        "/api/v1/documents",
        files={"file": ("guide.txt", b"Helpful documentation", "text/plain")},
        headers=first,
    )
    assert response.status_code == 202
    doc_id = response.json()["id"]
    assert queued == [doc_id]
    assert api.get(f"/api/v1/documents/{doc_id}", headers=second).status_code == 404
    worker.ingest_document(doc_id)
    assert api.get(f"/api/v1/documents/{doc_id}", headers=first).json()["status"] == "ready"
    with Session(engine) as db:
        chunks = db.scalars(select(DocumentChunk)).all()
        assert len(chunks) == 1
        assert chunks[0].content == "Helpful documentation"
        assert chunks[0].page == 1
        assert len(chunks[0].embedding) == 1536


def test_nomic_worker_stores_768_vector_and_model(client, monkeypatch):
    from app import worker
    from app.models import DocumentChunk

    api, engine = client
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "768")
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()
    auth = register_and_login(api, "nomic@example.com")
    monkeypatch.setattr(worker.ingest_task, "delay", lambda _: None)
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    monkeypatch.setattr(worker, "embed_texts", lambda texts: [[0.1] * 768 for _ in texts])
    response = api.post("/api/v1/documents", files={"file": ("guide.txt", b"text")}, headers=auth)
    worker.ingest_document(response.json()["id"])
    with Session(engine) as db:
        chunk = db.scalars(select(DocumentChunk)).one()
        assert len(chunk.embedding_768) == 768
        assert chunk.embedding is None
        assert chunk.embedding_model == "nomic-embed-text"


def test_upload_rejects_bad_files_and_queue_failure(client, monkeypatch):
    from app import worker

    api, _ = client
    auth = register_and_login(api, "one@example.com")
    assert (
        api.post("/api/v1/documents", files={"file": ("bad.exe", b"x")}, headers=auth).status_code
        == 422
    )
    assert (
        api.post("/api/v1/documents", files={"file": ("empty.txt", b"")}, headers=auth).status_code
        == 413
    )

    def unavailable(_):
        raise OSError("broker unavailable")

    monkeypatch.setattr(worker.ingest_task, "delay", unavailable)
    assert (
        api.post(
            "/api/v1/documents", files={"file": ("guide.txt", b"text")}, headers=auth
        ).status_code
        == 503
    )


def test_worker_retries_transient_failure(client, monkeypatch):
    import httpx

    from app import worker

    api, engine = client
    auth = register_and_login(api, "one@example.com")
    monkeypatch.setattr(worker.ingest_task, "delay", lambda _: None)
    response = api.post("/api/v1/documents", files={"file": ("guide.txt", b"text")}, headers=auth)
    document_id = response.json()["id"]
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    monkeypatch.setattr(worker, "embed_texts", lambda texts: [[0.1] * 1536 for _ in texts])
    actual_ingest = worker.ingest_document
    attempts = []

    def flaky_ingest(doc_id):
        attempts.append(doc_id)
        if len(attempts) == 1:
            raise httpx.ConnectError("temporary")
        actual_ingest(doc_id)

    monkeypatch.setattr(worker, "ingest_document", flaky_ingest)
    worker.ingest_task.apply(args=[document_id]).get(propagate=True)
    assert len(attempts) == 2
    assert api.get(f"/api/v1/documents/{document_id}", headers=auth).json()["status"] == "ready"


def test_draft_answer_uses_ticket_tenant_and_returns_citations(client, monkeypatch):
    from types import SimpleNamespace

    from app.ai import GeneratedAnswer
    from app.api import answers

    api, _ = client
    first = register_and_login(api, "one@example.com")
    second = register_and_login(api, "two@example.com")
    ticket = api.post(
        "/api/v1/tickets", json={"title": "Help", "description": "Question"}, headers=first
    ).json()
    chunk = SimpleNamespace(
        id="chunk-1", document_id="doc-1", content="evidence", page=1, position=0
    )
    observed = []
    monkeypatch.setattr(answers, "embed_texts", lambda _: [[0.1] * 1536])

    def retrieve(_db, org_id, _vector):
        observed.append(org_id)
        return [(chunk, "guide.txt")]

    monkeypatch.setattr(answers, "retrieve_chunks", retrieve)
    monkeypatch.setattr(
        answers,
        "generate_answer",
        lambda *_: GeneratedAnswer(answer="Draft", citations=["chunk-1"]),
    )
    url = f"/api/v1/tickets/{ticket['id']}/draft-answer"
    assert api.post(url, headers=second).status_code == 404
    assert not observed
    response = api.post(url, headers=first)
    assert response.status_code == 200
    assert response.json()["citations"][0]["document_id"] == "doc-1"
    assert len(observed) == 1
