from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auto_recovery import recover_stale_jobs
from app.config import get_settings
from app.job_leases import claim, finish
from app.models import Document, JobRecovery


def test_automatic_recovery_is_opt_in_bounded_and_audited(client, monkeypatch, caplog):
    api, engine = client
    user = api.post(
        "/api/v1/auth/register",
        json={"organization": "test", "email": "test@example.test", "password": token_urlsafe(24)},
    ).json()
    old = datetime.now(UTC) - timedelta(hours=2)
    with Session(engine) as db:
        jobs = [
            Document(
                organization_id=user["organization_id"],
                filename="stale.txt",
                content=b"test",
                status="processing",
                active_attempt_id="old-attempt",
                processing_started_at=old,
            ),
            Document(
                organization_id=user["organization_id"],
                filename="failed.txt",
                content=b"test",
                status="failed",
            ),
            Document(
                organization_id=user["organization_id"],
                filename="legacy.txt",
                content=b"test",
                status="processing",
                processing_started_at=old,
            ),
        ]
        db.add_all(jobs)
        db.commit()
        job_id = jobs[0].id
    queued = []
    tasks = {
        kind: SimpleNamespace(delay=lambda job_id: queued.append(job_id))
        for kind in ("documents", "analyses", "workflows")
    }
    with Session(engine) as db:
        assert recover_stale_jobs(db, tasks) == 0
    monkeypatch.setenv("AUTO_RECOVERY_ENABLED", "true")
    monkeypatch.setenv("AUTO_RECOVERY_MAX_ATTEMPTS", "1")
    get_settings.cache_clear()
    with Session(engine) as db:
        assert recover_stale_jobs(db, tasks) == 1
        record = db.scalar(select(JobRecovery))
        assert record.trigger == "automatic" and record.requested_by_id is None
        assert record.status == "enqueued" and record.previous_status == "processing"
        assert not finish(db, Document, job_id, "old-attempt", status="ready")
        assert claim(db, Document, job_id, "new-attempt")
        db.commit()
        doc = db.get(Document, job_id)
        doc.processing_started_at = old
        db.commit()
        assert recover_stale_jobs(db, tasks) == 0
        assert "exhausted automatic recovery attempts" in caplog.text
    assert queued == [job_id]


def test_automatic_queue_failure_is_audited(client, monkeypatch):
    api, engine = client
    user = api.post(
        "/api/v1/auth/register",
        json={"organization": "test", "email": "test@example.test", "password": token_urlsafe(24)},
    ).json()
    with Session(engine) as db:
        doc = Document(
            organization_id=user["organization_id"],
            filename="stale.txt",
            content=b"test",
            status="queued",
            queued_at=datetime.now(UTC) - timedelta(hours=2),
        )
        db.add(doc)
        db.commit()
        job_id = doc.id
    monkeypatch.setenv("AUTO_RECOVERY_ENABLED", "true")
    get_settings.cache_clear()

    def unavailable(_):
        raise OSError("broker unavailable")

    tasks = {"documents": SimpleNamespace(delay=unavailable)}
    with Session(engine) as db:
        assert recover_stale_jobs(db, tasks) == 0
        assert db.get(Document, job_id).status == "failed"
        assert db.scalar(select(JobRecovery)).status == "queue_failed"


def test_automatic_publish_uncertainty_does_not_override_worker(client, monkeypatch):
    api, engine = client
    user = api.post(
        "/api/v1/auth/register",
        json={"organization": "test", "email": "test@example.test", "password": token_urlsafe(24)},
    ).json()
    with Session(engine) as db:
        doc = Document(
            organization_id=user["organization_id"],
            filename="stale.txt",
            content=b"test",
            status="queued",
            queued_at=datetime.now(UTC) - timedelta(hours=2),
        )
        db.add(doc)
        db.commit()
        job_id = doc.id
    monkeypatch.setenv("AUTO_RECOVERY_ENABLED", "true")
    get_settings.cache_clear()

    def claimed_then_unavailable(published_id):
        with Session(engine) as worker_db:
            assert claim(worker_db, Document, published_id, "claimed")
            worker_db.commit()
        raise OSError("ambiguous publication")

    with Session(engine) as db:
        assert (
            recover_stale_jobs(db, {"documents": SimpleNamespace(delay=claimed_then_unavailable)})
            == 0
        )
        doc = db.get(Document, job_id)
        assert doc.status == "processing" and doc.active_attempt_id == "claimed"
        assert db.scalar(select(JobRecovery)).status == "publish_uncertain"
