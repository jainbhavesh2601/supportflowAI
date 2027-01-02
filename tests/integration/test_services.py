"""Opt-in integration checks. Use only disposable local test services."""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import Document, DocumentChunk, User
from app.retrieval import retrieve_chunks


@pytest.fixture
def services(monkeypatch):
    database_url = os.getenv("SUPPORTFLOW_TEST_DATABASE_URL")
    redis_url = os.getenv("SUPPORTFLOW_TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.skip("Disposable PostgreSQL and Redis test URLs are not configured")
    db = make_url(database_url)
    broker = urlparse(redis_url)
    if (
        db.drivername != "postgresql+psycopg"
        or db.database != "supportflow_test"
        or db.host not in {"localhost", "127.0.0.1"}
    ):
        pytest.fail("Integration tests require a local PostgreSQL database named supportflow_test")
    if (
        broker.scheme != "redis"
        or broker.hostname not in {"localhost", "127.0.0.1"}
        or broker.path != "/15"
    ):
        pytest.fail("Integration tests require local Redis database 15")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", redis_url)
    monkeypatch.setenv("JWT_SECRET", "integration-test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("AI_API_KEY", "test-only")
    monkeypatch.setenv("EMBEDDING_MODEL", "integration-embedding")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "768")
    monkeypatch.setenv("ANSWER_MODEL", "integration-answer")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "2")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "30")
    monkeypatch.setenv("RATE_LIMIT_KEY_PREFIX", "supportflow-test-" + uuid4().hex)
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(database_url)
    yield engine, redis_url
    engine.dispose()
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_readiness_and_shared_redis_limits(services, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_DEFAULT", "2")
    get_settings.cache_clear()
    command.check(Config("alembic.ini"))
    payload = {"email": "nobody@example.com", "password": "wrong"}
    with TestClient(app) as api:
        assert api.get("/ready").status_code == 200
        assert api.get("/api/v1/tickets").status_code == 401
        assert api.post("/api/v1/auth/login", json=payload).status_code == 401
    with TestClient(app) as api:
        assert api.get("/api/v1/documents").status_code == 401
        assert api.get("/api/v1/tickets").status_code == 429
        assert api.get("/health").status_code == 200
        assert api.post("/api/v1/auth/login", json=payload).status_code == 401
        blocked = api.post("/api/v1/auth/login", json=payload)
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1


def test_worker_ingestion_and_tenant_isolation(services, monkeypatch):
    from celery.contrib.testing.worker import start_worker

    from app import worker

    engine, redis_url = services
    queue = "supportflow-test-" + uuid4().hex
    monkeypatch.setattr(worker, "embed_texts", lambda texts: [[0.1] * 768 for _ in texts])
    previous_broker = worker.celery_app.conf.broker_url
    previous_queue = worker.celery_app.conf.task_default_queue
    worker.celery_app.conf.broker_url = redis_url
    worker.celery_app.conf.task_default_queue = queue
    suffix = uuid4().hex

    def register(api, email):
        payload = {"organization": email, "email": email, "password": "test-password-123"}
        assert api.post("/api/v1/auth/register", json=payload).status_code == 201
        response = api.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 200
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    try:
        with start_worker(  # noqa: SIM117
            worker.celery_app,
            pool="solo",
            concurrency=1,
            queues=[queue],
            perform_ping_check=False,
            loglevel="WARNING",
        ):
            with TestClient(app) as api:
                first_email = f"first-{suffix}@example.com"
                first = register(api, first_email)
                second = register(api, f"second-{suffix}@example.com")
                response = api.post(
                    "/api/v1/documents",
                    headers=first,
                    files={"file": ("guide.txt", b"Test support document", "text/plain")},
                )
                assert response.status_code == 202
                document_id = response.json()["id"]
                for _ in range(30):
                    result = api.get(f"/api/v1/documents/{document_id}", headers=first).json()
                    if result["status"] in {"ready", "failed"}:
                        break
                    time.sleep(1)
                assert result["status"] == "ready"
                assert (
                    api.get(f"/api/v1/documents/{document_id}", headers=second).status_code == 404
                )
                with Session(engine) as db:
                    chunk = db.scalar(
                        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
                    )
                    assert chunk is not None and len(chunk.embedding_768) == 768
                    assert retrieve_chunks(db, chunk.organization_id, [0.1] * 768)
                    second_user = db.scalar(
                        select(User).where(User.email == f"second-{suffix}@example.com")
                    )
                    assert not retrieve_chunks(db, second_user.organization_id, [0.1] * 768)
    finally:
        worker.celery_app.conf.broker_url = previous_broker
        worker.celery_app.conf.task_default_queue = previous_queue


def test_stale_attempt_cannot_overwrite_recovered_document(services, monkeypatch):
    from app import worker

    engine, _ = services
    started = threading.Event()
    release = threading.Event()
    calls = []
    errors = []

    def embeddings(texts):
        calls.append(1)
        if len(calls) == 1:
            started.set()
            if not release.wait(30):
                raise TimeoutError("test worker was not released")
            return [[0.9] * 768 for _ in texts]
        return [[0.1] * 768 for _ in texts]

    monkeypatch.setattr(worker, "embed_texts", embeddings)
    monkeypatch.setattr(worker.ingest_task, "delay", lambda _: None)
    suffix = uuid4().hex
    with TestClient(app) as api:
        payload = {
            "organization": "Test",
            "email": f"recovery-{suffix}@example.com",
            "password": "test-password-123",
        }
        assert api.post("/api/v1/auth/register", json=payload).status_code == 201
        login = api.post("/api/v1/auth/login", json=payload)
        auth = {"Authorization": "Bearer " + login.json()["access_token"]}
        created = api.post(
            "/api/v1/documents",
            headers=auth,
            files={"file": ("guide.txt", b"test document", "text/plain")},
        )
        document_id = created.json()["id"]

        def old_worker():
            try:
                worker.ingest_document(document_id, "old-attempt")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        thread = threading.Thread(target=old_worker, daemon=True)
        thread.start()
        try:
            assert started.wait(10)
            with Session(engine) as db:
                document = db.get(Document, document_id)
                document.processing_started_at = datetime.now(UTC) - timedelta(hours=2)
                db.commit()

            def recover(_):
                return api.post(
                    f"/api/v1/jobs/documents/{document_id}/retry", headers=auth
                ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(recover, range(2))) == [202, 409]
            assert (
                len(
                    api.get(f"/api/v1/jobs/documents/{document_id}/recoveries", headers=auth).json()
                )
                == 1
            )
            worker.ingest_document(document_id, "new-attempt")
        finally:
            release.set()
            thread.join(timeout=10)
        assert not thread.is_alive() and not errors
        with Session(engine) as db:
            document = db.get(Document, document_id)
            chunk = db.scalar(select(DocumentChunk).where(DocumentChunk.document_id == document_id))
            assert document.status == "ready"
            assert chunk is not None and abs(float(chunk.embedding_768[0]) - 0.1) < 0.0001


def test_uncertain_publish_does_not_overwrite_claimed_job(services, monkeypatch):
    from app import worker
    from app.job_leases import claim

    engine, _ = services
    suffix = uuid4().hex
    with TestClient(app) as api:
        payload = {
            "organization": "Test",
            "email": f"publish-{suffix}@example.com",
            "password": "test-password-123",
        }
        assert api.post("/api/v1/auth/register", json=payload).status_code == 201
        login = api.post("/api/v1/auth/login", json=payload)
        auth = {"Authorization": "Bearer " + login.json()["access_token"]}
        with Session(engine) as db:
            user = db.scalar(select(User).where(User.email == payload["email"]))
            document = Document(
                organization_id=user.organization_id,
                filename="test.txt",
                content=b"test",
                status="failed",
            )
            db.add(document)
            db.commit()
            db.refresh(document)
            document_id = document.id

        def claimed_then_unavailable(job_id):
            with Session(engine) as db:
                assert claim(db, Document, job_id, "claimed-attempt")
                db.commit()
            raise OSError("ambiguous publish")

        monkeypatch.setattr(worker.ingest_task, "delay", claimed_then_unavailable)
        response = api.post(f"/api/v1/jobs/documents/{document_id}/retry", headers=auth)
        assert response.status_code == 503
        history = api.get(f"/api/v1/jobs/documents/{document_id}/recoveries", headers=auth).json()
        assert history[0]["status"] == "publish_uncertain"
        with Session(engine) as db:
            document = db.get(Document, document_id)
            assert (
                document.status == "processing" and document.active_attempt_id == "claimed-attempt"
            )


def test_automatic_recovery_concurrent_scanners_enqueue_once(services, monkeypatch):
    from secrets import token_urlsafe
    from types import SimpleNamespace

    from app.auto_recovery import recover_stale_jobs
    from app.models import JobRecovery

    engine, _ = services
    monkeypatch.setenv("AUTO_RECOVERY_ENABLED", "true")
    get_settings.cache_clear()
    suffix = uuid4().hex
    with TestClient(app) as api:
        user = api.post(
            "/api/v1/auth/register",
            json={
                "organization": "test",
                "email": f"auto-{suffix}@example.test",
                "password": token_urlsafe(24),
            },
        ).json()
    with Session(engine) as db:
        document = Document(
            organization_id=user["organization_id"],
            filename="stale.txt",
            content=b"test",
            status="processing",
            processing_started_at=datetime.now(UTC) - timedelta(hours=2),
            active_attempt_id="old-attempt",
        )
        db.add(document)
        db.commit()
        document_id = document.id
    queued = []
    tasks = {
        kind: SimpleNamespace(delay=lambda job_id: queued.append(job_id))
        for kind in ("documents", "analyses", "workflows")
    }
    barrier = threading.Barrier(2)

    def scan(_):
        with Session(engine) as db:
            barrier.wait(timeout=10)
            return recover_stale_jobs(db, tasks)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(scan, range(2))) == 1
    assert queued == [document_id]
    with Session(engine) as db:
        records = db.scalars(select(JobRecovery).where(JobRecovery.job_id == document_id)).all()
        assert len(records) == 1 and records[0].trigger == "automatic"


def test_postgres_audit_history_is_isolated_by_organization(services):
    from secrets import token_urlsafe

    suffix = uuid4().hex
    password = token_urlsafe(24)
    with TestClient(app) as api:
        headers = []
        for name in ("first", "second"):
            email = f"audit-{name}-{suffix}@example.test"
            payload = {"organization": name, "email": email, "password": password}
            assert api.post("/api/v1/auth/register", json=payload).status_code == 201
            token = api.post(
                "/api/v1/auth/login", json={"email": email, "password": password}
            ).json()["access_token"]
            headers.append({"Authorization": f"Bearer {token}"})
        ticket = api.post(
            "/api/v1/tickets", headers=headers[0], json={"title": "test", "description": "private"}
        ).json()
        first = api.get("/api/v1/audit-events", headers=headers[0]).json()
        other = api.get("/api/v1/audit-events", headers=headers[1]).json()
        assert any(
            event["action"] == "ticket.created" and event["resource_id"] == ticket["id"]
            for event in first
        )
        assert all(event["resource_id"] != ticket["id"] for event in other)


def test_automatic_analysis_runs_in_worker_and_remains_tenant_scoped(services, monkeypatch):
    from secrets import token_urlsafe

    from celery.contrib.testing.worker import start_worker

    from app import worker
    from app.ai import TicketAnalysisResult

    _, redis_url = services
    monkeypatch.setenv("AUTO_ANALYZE_NEW_TICKETS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(
        worker,
        "analyze_ticket",
        lambda *_: TicketAnalysisResult(
            category="account", priority="low", sentiment="neutral", summary="Test summary"
        ),
    )
    previous_broker = worker.celery_app.conf.broker_url
    previous_queue = worker.celery_app.conf.task_default_queue
    queue = "supportflow-test-" + uuid4().hex
    worker.celery_app.conf.broker_url = redis_url
    worker.celery_app.conf.task_default_queue = queue
    password = token_urlsafe(24)
    suffix = uuid4().hex
    try:
        with start_worker(  # noqa: SIM117
            worker.celery_app,
            pool="solo",
            concurrency=1,
            queues=[queue],
            perform_ping_check=False,
            loglevel="WARNING",
        ):
            with TestClient(app) as api:
                headers = []
                for name in ("first", "second"):
                    email = f"automatic-{name}-{suffix}@example.test"
                    assert (
                        api.post(
                            "/api/v1/auth/register",
                            json={"organization": name, "email": email, "password": password},
                        ).status_code
                        == 201
                    )
                    token = api.post(
                        "/api/v1/auth/login", json={"email": email, "password": password}
                    ).json()["access_token"]
                    headers.append({"Authorization": f"Bearer {token}"})
                response = api.post(
                    "/api/v1/tickets",
                    headers=headers[0],
                    json={"title": "test", "description": "details"},
                )
                assert response.status_code == 201
                ticket = response.json()
                assert ticket["automatic_analysis_queue_status"] == "enqueued"
                url = f"/api/v1/tickets/{ticket['id']}/analyses/{ticket['automatic_analysis_id']}"
                assert api.get(url, headers=headers[1]).status_code == 404
                for _ in range(100):
                    analysis = api.get(url, headers=headers[0]).json()
                    if analysis["status"] == "complete":
                        break
                    time.sleep(0.1)
                assert analysis["status"] == "complete" and analysis["category"] == "account"
    finally:
        worker.celery_app.conf.broker_url = previous_broker
        worker.celery_app.conf.task_default_queue = previous_queue


def test_job_monitor_uses_postgres_tenant_filter_and_stale_cutoff(services):
    from secrets import token_urlsafe

    engine, _ = services
    password = token_urlsafe(24)
    suffix = uuid4().hex
    with TestClient(app) as api:
        headers = []
        users = []
        for name in ("first", "second"):
            email = f"monitor-{name}-{suffix}@example.test"
            user = api.post(
                "/api/v1/auth/register",
                json={"organization": name, "email": email, "password": password},
            ).json()
            token = api.post(
                "/api/v1/auth/login", json={"email": email, "password": password}
            ).json()["access_token"]
            users.append(user)
            headers.append({"Authorization": f"Bearer {token}"})
        with Session(engine) as db:
            for user in users:
                db.add(
                    Document(
                        organization_id=user["organization_id"],
                        filename="private.txt",
                        content=b"private",
                        status="processing",
                        processing_started_at=datetime.now(UTC) - timedelta(hours=2),
                        active_attempt_id="old-attempt",
                    )
                )
            db.commit()
        for auth in headers:
            response = api.get("/api/v1/jobs/documents?stale_only=true", headers=auth)
            assert response.status_code == 200
            page = response.json()
            assert page["total"] == 1 and page["items"][0]["recovery_eligible"]
            assert "private" not in response.text
