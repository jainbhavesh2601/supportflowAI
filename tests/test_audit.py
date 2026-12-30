from secrets import token_urlsafe

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ticket


def account(api, email):
    password = token_urlsafe(24)
    user = api.post(
        "/api/v1/auth/register",
        json={"organization": email, "email": email, "password": password},
    ).json()
    token = api.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
        "access_token"
    ]
    return user, {"Authorization": f"Bearer {token}"}


def test_audit_is_tenant_scoped_admin_only_and_excludes_content(client, monkeypatch):
    from app import worker

    api, _ = client
    first, first_auth = account(api, "first@example.test")
    _, second_auth = account(api, "second@example.test")
    monkeypatch.setattr(worker.ingest_task, "delay", lambda _: None)
    ticket = api.post(
        "/api/v1/tickets",
        headers=first_auth,
        json={"title": "sensitive title", "description": "sensitive description"},
    ).json()
    assert (
        api.patch(
            f"/api/v1/tickets/{ticket['id']}", headers=first_auth, json={"status": "closed"}
        ).status_code
        == 200
    )
    document = api.post(
        "/api/v1/documents",
        headers=first_auth,
        files={"file": ("secret.txt", b"sensitive content")},
    ).json()
    invitation = api.post(
        "/api/v1/organization/invitations",
        headers=first_auth,
        json={"email": "viewer@example.test", "role": "viewer"},
    ).json()
    viewer_password = token_urlsafe(24)
    viewer = api.post(
        "/api/v1/invitations/accept",
        json={"token": invitation["token"], "password": viewer_password},
    ).json()
    viewer_token = api.post(
        "/api/v1/auth/login", json={"email": "viewer@example.test", "password": viewer_password}
    ).json()["access_token"]
    viewer_auth = {"Authorization": f"Bearer {viewer_token}"}
    assert api.get("/api/v1/audit-events").status_code == 401
    assert api.get("/api/v1/audit-events", headers=viewer_auth).status_code == 403
    assert (
        api.patch(
            f"/api/v1/organization/members/{viewer['id']}",
            headers=first_auth,
            json={"role": "agent"},
        ).status_code
        == 200
    )
    response = api.get("/api/v1/audit-events", headers=first_auth)
    assert response.headers["cache-control"] == "no-store"
    events = response.json()
    actions = {event["action"] for event in events}
    assert {
        "organization.registered",
        "auth.login",
        "ticket.created",
        "ticket.updated",
        "document.uploaded",
        "invitation.created",
        "invitation.accepted",
        "member.role_changed",
    } <= actions
    assert any(event["resource_id"] == document["id"] for event in events)
    assert any(event["actor_id"] == viewer["id"] for event in events)
    assert all(event["actor_id"] in {first["id"], viewer["id"]} for event in events)
    assert "sensitive" not in str(events) and invitation["token"] not in str(events)
    other = api.get("/api/v1/audit-events", headers=second_auth).json()
    assert not any(event["resource_id"] == ticket["id"] for event in other)
    assert len(api.get("/api/v1/audit-events?limit=1", headers=first_auth).json()) == 1
    assert api.get("/api/v1/audit-events?limit=101", headers=first_auth).status_code == 422


def test_ticket_write_rolls_back_if_audit_fails(client, monkeypatch):
    api, engine = client
    _, auth = account(api, "first@example.test")

    def fail(*_args):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr("app.api.tickets.record", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        api.post("/api/v1/tickets", headers=auth, json={"title": "test", "description": "test"})
    with Session(engine) as db:
        assert db.scalars(select(Ticket)).all() == []
