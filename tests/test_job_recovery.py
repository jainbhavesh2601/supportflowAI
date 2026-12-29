from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.job_leases import claim, fail, finish
from app.models import Document, JobRecovery, SupportWorkflow, Ticket, TicketAnalysis, User


def register(api, email):
    payload = {"organization": email, "email": email, "password": "a-secure-password"}
    assert api.post("/api/v1/auth/register", json=payload).status_code == 201
    login = api.post("/api/v1/auth/login", json=payload)
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def create_jobs(engine, email):
    old = datetime.now(UTC) - timedelta(hours=2)
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == email))
        ticket = Ticket(
            organization_id=user.organization_id,
            created_by_id=user.id,
            title="Test",
            description="Test",
        )
        db.add(ticket)
        db.flush()
        document = Document(
            organization_id=user.organization_id,
            filename="test.txt",
            content=b"test",
            status="failed",
        )
        analysis = TicketAnalysis(
            organization_id=user.organization_id,
            ticket_id=ticket.id,
            requested_by_id=user.id,
            ticket_title=ticket.title,
            ticket_description=ticket.description,
            model="test",
            status="processing",
            processing_started_at=old,
            active_attempt_id="old-attempt",
        )
        workflow = SupportWorkflow(
            organization_id=user.organization_id,
            ticket_id=ticket.id,
            requested_by_id=user.id,
            ticket_title=ticket.title,
            ticket_description=ticket.description,
            answer_model="test",
            embedding_model="test",
            embedding_dimensions=1536,
            escalate_high_priority=True,
            escalate_negative_sentiment=True,
            status="queued",
            queued_at=old,
        )
        db.add_all([document, analysis, workflow])
        db.commit()
        return {"documents": document.id, "analyses": analysis.id, "workflows": workflow.id}


def test_admin_recovery_is_scoped_and_audited(client, monkeypatch):
    from app import worker

    api, engine = client
    admin = register(api, "admin@example.com")
    other = register(api, "other@example.com")
    invite = api.post(
        "/api/v1/organization/invitations",
        headers=admin,
        json={"email": "agent@example.com", "role": "agent"},
    )
    api.post(
        "/api/v1/invitations/accept",
        json={"token": invite.json()["token"], "password": "agent-password-123"},
    )
    login = api.post(
        "/api/v1/auth/login", json={"email": "agent@example.com", "password": "agent-password-123"}
    )
    agent = {"Authorization": "Bearer " + login.json()["access_token"]}
    jobs = create_jobs(engine, "admin@example.com")
    queued = []
    for task in (worker.ingest_task, worker.analyze_task, worker.workflow_task):
        monkeypatch.setattr(task, "delay", lambda job_id: queued.append(job_id))
    for kind, job_id in jobs.items():
        url = f"/api/v1/jobs/{kind}/{job_id}/retry"
        assert api.post(url, headers=agent).status_code == 403
        assert api.post(url, headers=other).status_code == 404
        response = api.post(url, headers=admin)
        assert response.status_code == 202 and response.json()["status"] == "enqueued"
        assert api.post(url, headers=admin).status_code == 409
        history = api.get(f"/api/v1/jobs/{kind}/{job_id}/recoveries", headers=admin).json()
        assert len(history) == 1 and history[0]["status"] == "enqueued"
        assert api.get(f"/api/v1/jobs/{kind}/{job_id}/recoveries", headers=other).status_code == 404
    assert set(queued) == set(jobs.values())
    with Session(engine) as db:
        assert (
            db.scalar(
                select(TicketAnalysis).where(TicketAnalysis.id == jobs["analyses"])
            ).active_attempt_id
            is None
        )
        assert len(db.scalars(select(JobRecovery)).all()) == 3


def test_active_and_legacy_processing_jobs_are_not_requeued(client, monkeypatch):
    from app import worker

    api, engine = client
    admin = register(api, "admin@example.com")
    jobs = create_jobs(engine, "admin@example.com")
    monkeypatch.setattr(worker.analyze_task, "delay", lambda _: None)
    with Session(engine) as db:
        analysis = db.get(TicketAnalysis, jobs["analyses"])
        analysis.processing_started_at = datetime.now(UTC)
        db.commit()
    url = f"/api/v1/jobs/analyses/{jobs['analyses']}/retry"
    assert api.post(url, headers=admin).status_code == 409
    with Session(engine) as db:
        analysis = db.get(TicketAnalysis, jobs["analyses"])
        analysis.processing_started_at = None
        analysis.active_attempt_id = None
        db.commit()
    assert api.post(url, headers=admin).status_code == 409


def test_attempt_fence_prevents_old_results_and_duplicate_claims(client):
    api, engine = client
    register(api, "admin@example.com")
    jobs = create_jobs(engine, "admin@example.com")
    for kind, model in (
        ("documents", Document),
        ("analyses", TicketAnalysis),
        ("workflows", SupportWorkflow),
    ):
        job_id = jobs[kind]
        with Session(engine) as db:
            job = db.get(model, job_id)
            job.status = "queued"
            job.active_attempt_id = None
            db.commit()
        with Session(engine) as db:
            assert claim(db, model, job_id, "old-attempt")
            db.commit()
        with Session(engine) as db:
            assert not claim(db, model, job_id, "duplicate")
            job = db.get(model, job_id)
            job.status = "queued"
            job.active_attempt_id = None
            db.commit()
        with Session(engine) as db:
            assert claim(db, model, job_id, "new-attempt")
            db.commit()
        with Session(engine) as db:
            assert not finish(db, model, job_id, "old-attempt", status="complete")
            assert not fail(db, model, job_id, "old-attempt", False, "Job")
            assert finish(db, model, job_id, "new-attempt", status="complete")
            db.commit()


def test_queue_failure_is_recorded_and_recoverable(client, monkeypatch):
    from app import worker

    api, engine = client
    admin = register(api, "admin@example.com")
    job_id = create_jobs(engine, "admin@example.com")["documents"]

    def unavailable(_):
        raise OSError("broker unavailable")

    monkeypatch.setattr(worker.ingest_task, "delay", unavailable)
    response = api.post(f"/api/v1/jobs/documents/{job_id}/retry", headers=admin)
    assert response.status_code == 503
    assert "recovery_id" in response.json()["detail"]
    history = api.get(f"/api/v1/jobs/documents/{job_id}/recoveries", headers=admin).json()
    assert history[0]["status"] == "queue_failed"
    with Session(engine) as db:
        assert db.get(Document, job_id).status == "failed"


def test_recovery_publish_uncertainty_does_not_overwrite_claimed_job(client, monkeypatch):
    from app import worker

    api, engine = client
    admin = register(api, "admin@example.com")
    job_id = create_jobs(engine, "admin@example.com")["documents"]

    def claimed_then_unavailable(published_id):
        with Session(engine) as db:
            assert claim(db, Document, published_id, "new-attempt")
            db.commit()
        raise OSError("ambiguous publish")

    monkeypatch.setattr(worker.ingest_task, "delay", claimed_then_unavailable)
    response = api.post(f"/api/v1/jobs/documents/{job_id}/retry", headers=admin)
    assert response.status_code == 503
    history = api.get(f"/api/v1/jobs/documents/{job_id}/recoveries", headers=admin).json()
    assert history[0]["status"] == "publish_uncertain"
    with Session(engine) as db:
        job = db.get(Document, job_id)
        assert job.status == "processing" and job.active_attempt_id == "new-attempt"


@pytest.mark.parametrize("kind", ["documents", "analyses", "workflows"])
def test_initial_publish_uncertainty_does_not_overwrite_claimed_job(client, monkeypatch, kind):
    from app import worker
    from app.config import get_settings

    api, engine = client
    admin = register(api, "admin@example.com")
    jobs = create_jobs(engine, "admin@example.com")
    with Session(engine) as db:
        ticket_id = db.get(TicketAnalysis, jobs["analyses"]).ticket_id
    monkeypatch.setenv("AI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("AI_API_KEY", "test-only")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding")
    get_settings.cache_clear()
    model, task = {
        "documents": (Document, worker.ingest_task),
        "analyses": (TicketAnalysis, worker.analyze_task),
        "workflows": (SupportWorkflow, worker.workflow_task),
    }[kind]

    def claimed_then_unavailable(job_id):
        with Session(engine) as db:
            assert claim(db, model, job_id, "claimed-attempt")
            db.commit()
        raise OSError("ambiguous publish")

    monkeypatch.setattr(task, "delay", claimed_then_unavailable)
    if kind == "documents":
        response = api.post(
            "/api/v1/documents", headers=admin, files={"file": ("guide.txt", b"text")}
        )
    else:
        response = api.post(f"/api/v1/tickets/{ticket_id}/{kind}", headers=admin)
    assert response.status_code == 503
    job_id = response.json()["detail"]["job_id"]
    with Session(engine) as db:
        job = db.get(model, job_id)
        assert job.status == "processing" and job.active_attempt_id == "claimed-attempt"
