from secrets import token_urlsafe

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.job_leases import claim
from app.models import Ticket, TicketAnalysis


def authorization(api):
    password = token_urlsafe(24)
    payload = {"organization": "test", "email": "test@example.test", "password": password}
    assert api.post("/api/v1/auth/register", json=payload).status_code == 201
    token = api.post(
        "/api/v1/auth/login", json={"email": payload["email"], "password": password}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def enable(monkeypatch):
    monkeypatch.setenv("AUTO_ANALYZE_NEW_TICKETS", "true")
    monkeypatch.setenv("AI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("AI_API_KEY", token_urlsafe(24))
    get_settings.cache_clear()


def test_automatic_analysis_is_disabled_by_default(client):
    api, engine = client
    auth = authorization(api)
    response = api.post(
        "/api/v1/tickets", headers=auth, json={"title": "test", "description": "test"}
    )
    assert response.status_code == 201 and response.json()["automatic_analysis_id"] is None
    with Session(engine) as db:
        assert db.scalars(select(TicketAnalysis)).all() == []


def test_automatic_analysis_requires_configuration_before_ticket_creation(client, monkeypatch):
    api, engine = client
    auth = authorization(api)
    monkeypatch.setenv("AUTO_ANALYZE_NEW_TICKETS", "true")
    monkeypatch.setenv("AI_BASE_URL", "")
    get_settings.cache_clear()
    response = api.post(
        "/api/v1/tickets", headers=auth, json={"title": "test", "description": "test"}
    )
    assert response.status_code == 503
    with Session(engine) as db:
        assert db.scalars(select(Ticket)).all() == []


@pytest.mark.parametrize("publish", ["success", "failure", "uncertain"])
def test_automatic_analysis_preserves_ticket_and_reports_queue_state(client, monkeypatch, publish):
    from app import worker

    api, engine = client
    auth = authorization(api)
    enable(monkeypatch)
    queued = []

    def publish_task(job_id):
        queued.append(job_id)
        if publish == "uncertain":
            with Session(engine) as db:
                assert claim(db, TicketAnalysis, job_id, "test-attempt")
                db.commit()
        if publish != "success":
            raise OSError("test broker failure")

    monkeypatch.setattr(worker.analyze_task, "delay", publish_task)
    response = api.post(
        "/api/v1/tickets", headers=auth, json={"title": "test", "description": "details"}
    )
    assert response.status_code == 201
    body = response.json()
    assert queued == [body["automatic_analysis_id"]]
    assert (
        body["automatic_analysis_queue_status"]
        == {"success": "enqueued", "failure": "failed", "uncertain": "uncertain"}[publish]
    )
    analysis = api.get(
        f"/api/v1/tickets/{body['id']}/analyses/{body['automatic_analysis_id']}", headers=auth
    ).json()
    assert (
        analysis["status"]
        == {"success": "queued", "failure": "failed", "uncertain": "processing"}[publish]
    )
