from types import SimpleNamespace

import httpx

from app.ai import GeneratedAnswer, TicketAnalysisResult
from app.config import get_settings


def register_and_login(client, email):
    payload = {"organization": email, "email": email, "password": "a-secure-password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def configure(monkeypatch, engine):
    from app import worker, workflow_tasks

    monkeypatch.setenv("AI_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("AI_API_KEY", "test-only")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding")
    monkeypatch.setenv("ESCALATE_HIGH_PRIORITY", "true")
    monkeypatch.setenv("ESCALATE_NEGATIVE_SENTIMENT", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(worker.workflow_task, "delay", lambda _: None)
    monkeypatch.setattr(worker, "get_engine", lambda: engine)
    monkeypatch.setattr(workflow_tasks, "get_engine", lambda: engine)
    monkeypatch.setattr(workflow_tasks, "embed_texts", lambda _: [[0.1] * 1536])
    return worker, workflow_tasks


def create_ticket(api, auth):
    response = api.post(
        "/api/v1/tickets", headers=auth, json={"title": "Help", "description": "A problem"}
    )
    assert response.status_code == 201
    return response.json()["id"]


def start(api, ticket_id, auth):
    base = f"/api/v1/tickets/{ticket_id}/workflows"
    response = api.post(base, headers=auth)
    assert response.status_code == 202
    return base + "/" + response.json()["id"], response.json()["id"]


def add_agent(api, admin):
    response = api.post(
        "/api/v1/organization/invitations",
        headers=admin,
        json={"email": "agent@example.com", "role": "agent"},
    )
    token = response.json()["token"]
    assert (
        api.post(
            "/api/v1/invitations/accept", json={"token": token, "password": "agent-password-123"}
        ).status_code
        == 201
    )
    login = api.post(
        "/api/v1/auth/login", json={"email": "agent@example.com", "password": "agent-password-123"}
    )
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def test_escalation_review_and_audit(client, monkeypatch):
    api, engine = client
    worker, tasks = configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    outsider = register_and_login(api, "other@example.com")
    agent = add_agent(api, admin)
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, admin)
    assert (
        api.patch(
            f"/api/v1/tickets/{ticket_id}", headers=admin, json={"title": "Changed"}
        ).status_code
        == 200
    )
    assert api.get(url, headers=outsider).status_code == 404
    assert api.post(url + "/review", headers=admin, json={"decision": "approve"}).status_code == 409
    analysis = TicketAnalysisResult(
        category="technical", priority="high", sentiment="negative", summary="Issue"
    )
    monkeypatch.setattr(tasks, "analyze_ticket", lambda *_: analysis)
    chunk = SimpleNamespace(
        id="chunk-1", document_id="doc-1", content="Evidence", page=1, position=0
    )
    monkeypatch.setattr(tasks, "retrieve_chunks", lambda *_: [(chunk, "guide.txt")])
    monkeypatch.setattr(
        tasks, "generate_answer", lambda *_: GeneratedAnswer(answer="Draft", citations=["chunk-1"])
    )
    worker.workflow_task.apply(args=[workflow_id]).get(propagate=True)
    worker.workflow_task.apply(args=[workflow_id]).get(propagate=True)
    result = api.get(url, headers=admin).json()
    assert result["status"] == "awaiting_review"
    assert result["ticket_title"] == "Help"
    assert result["escalated"] is True
    assert set(result["escalation_reasons"]) == {"high_priority", "negative_sentiment"}
    assert result["citations"][0]["excerpt"] == "Evidence"
    assert [
        item["id"] for item in api.get("/api/v1/workflows/escalations", headers=admin).json()
    ] == [workflow_id]
    assert api.get("/api/v1/workflows/escalations", headers=outsider).json() == []
    assert api.get("/api/v1/workflows/escalations", headers=agent).status_code == 403
    assert api.post(url + "/review", headers=agent, json={"decision": "approve"}).status_code == 403
    approved = api.post(
        url + "/review",
        headers=admin,
        json={"decision": "approve", "edited_answer": "Edited response"},
    )
    assert approved.status_code == 200 and approved.json()["reviewed_answer"] == "Edited response"
    assert api.get("/api/v1/workflows/escalations", headers=admin).json() == []
    assert (
        api.post(
            url + "/review", headers=admin, json={"decision": "reject", "reason": "late"}
        ).status_code
        == 409
    )
    events = api.get(url + "/events", headers=admin).json()
    assert [event["action"] for event in events] == [
        "created",
        "processing",
        "escalated",
        "approved",
    ]
    assert api.get(url + "/events", headers=outsider).status_code == 404


def test_viewer_can_read_but_cannot_start_or_review(client, monkeypatch):
    api, engine = client
    configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    invite = api.post(
        "/api/v1/organization/invitations",
        headers=admin,
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert (
        api.post(
            "/api/v1/invitations/accept",
            json={"token": invite.json()["token"], "password": "viewer-password-123"},
        ).status_code
        == 201
    )
    login = api.post(
        "/api/v1/auth/login",
        json={"email": "viewer@example.com", "password": "viewer-password-123"},
    )
    viewer = {"Authorization": "Bearer " + login.json()["access_token"]}
    ticket_id = create_ticket(api, admin)
    url, _ = start(api, ticket_id, admin)
    assert api.get(url, headers=viewer).status_code == 200
    assert api.get(url + "/events", headers=viewer).status_code == 200
    assert api.post(f"/api/v1/tickets/{ticket_id}/workflows", headers=viewer).status_code == 403
    assert (
        api.post(url + "/review", headers=viewer, json={"decision": "approve"}).status_code == 403
    )


def test_no_sources_escalates_and_requires_human_text(client, monkeypatch):
    api, engine = client
    worker, tasks = configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, admin)
    monkeypatch.setattr(
        tasks,
        "analyze_ticket",
        lambda *_: TicketAnalysisResult(
            category="other", priority="low", sentiment="neutral", summary="Question"
        ),
    )
    monkeypatch.setattr(tasks, "retrieve_chunks", lambda *_: [])
    worker.workflow_task.apply(args=[workflow_id]).get(propagate=True)
    result = api.get(url, headers=admin).json()
    assert result["escalation_reasons"] == ["no_sources"] and result["generated_answer"] is None
    assert api.post(url + "/review", headers=admin, json={"decision": "approve"}).status_code == 422
    assert (
        api.post(
            url + "/review",
            headers=admin,
            json={"decision": "approve", "edited_answer": "Please contact support."},
        ).status_code
        == 200
    )


def test_workflow_retries_and_rejection(client, monkeypatch):
    api, engine = client
    worker, tasks = configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    agent = add_agent(api, admin)
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, agent)
    attempts = []

    def flaky(*_):
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ConnectError("temporary")
        return TicketAnalysisResult(
            category="other", priority="low", sentiment="neutral", summary="Question"
        )

    monkeypatch.setattr(tasks, "analyze_ticket", flaky)
    chunk = SimpleNamespace(
        id="chunk-1", document_id="doc-1", content="Evidence", page=1, position=0
    )
    monkeypatch.setattr(tasks, "retrieve_chunks", lambda *_: [(chunk, "guide.txt")])
    monkeypatch.setattr(
        tasks, "generate_answer", lambda *_: GeneratedAnswer(answer="Draft", citations=["chunk-1"])
    )
    worker.workflow_task.apply(args=[workflow_id]).get(propagate=True)
    assert len(attempts) == 2
    assert api.post(url + "/review", headers=agent, json={"decision": "reject"}).status_code == 422
    rejected = api.post(
        url + "/review", headers=agent, json={"decision": "reject", "reason": "Needs revision"}
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    actions = [event["action"] for event in api.get(url + "/events", headers=admin).json()]
    assert actions == [
        "created",
        "processing",
        "retrying",
        "processing",
        "awaiting_review",
        "rejected",
    ]


def test_invalid_model_output_fails_closed(client, monkeypatch):
    api, engine = client
    worker, tasks = configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, admin)

    def invalid(*_):
        raise ValueError("invalid model output")

    monkeypatch.setattr(tasks, "analyze_ticket", invalid)
    assert worker.workflow_task.apply(args=[workflow_id], throw=False).failed()
    assert api.get(url, headers=admin).json()["status"] == "failed"
    assert (
        api.post(
            url + "/review", headers=admin, json={"decision": "approve", "edited_answer": "text"}
        ).status_code
        == 409
    )
    assert [event["action"] for event in api.get(url + "/events", headers=admin).json()] == [
        "created",
        "processing",
        "failed",
    ]


def test_policy_snapshot_and_agent_review(client, monkeypatch):
    api, engine = client
    worker, tasks = configure(monkeypatch, engine)
    monkeypatch.setenv("ESCALATE_HIGH_PRIORITY", "false")
    monkeypatch.setenv("ESCALATE_NEGATIVE_SENTIMENT", "false")
    get_settings.cache_clear()
    admin = register_and_login(api, "admin@example.com")
    agent = add_agent(api, admin)
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, agent)
    monkeypatch.setenv("ESCALATE_HIGH_PRIORITY", "true")
    monkeypatch.setenv("ESCALATE_NEGATIVE_SENTIMENT", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(
        tasks,
        "analyze_ticket",
        lambda *_: TicketAnalysisResult(
            category="other", priority="high", sentiment="negative", summary="Issue"
        ),
    )
    chunk = SimpleNamespace(
        id="chunk-1", document_id="doc-1", content="Evidence", page=1, position=0
    )
    monkeypatch.setattr(tasks, "retrieve_chunks", lambda *_: [(chunk, "guide.txt")])
    monkeypatch.setattr(
        tasks, "generate_answer", lambda *_: GeneratedAnswer(answer="Draft", citations=["chunk-1"])
    )
    worker.workflow_task.apply(args=[workflow_id]).get(propagate=True)
    result = api.get(url, headers=agent).json()
    assert result["escalation_reasons"] == []
    assert (
        api.post(url + "/review", headers=agent, json={"decision": "approve"}).json()["status"]
        == "approved"
    )


def test_queue_failure_and_model_change_are_recorded(client, monkeypatch):
    api, engine = client
    worker, _tasks = configure(monkeypatch, engine)
    admin = register_and_login(api, "admin@example.com")
    ticket_id = create_ticket(api, admin)
    url, workflow_id = start(api, ticket_id, admin)
    monkeypatch.setenv("EMBEDDING_MODEL", "different-model")
    get_settings.cache_clear()
    assert worker.workflow_task.apply(args=[workflow_id], throw=False).failed()
    assert api.get(url, headers=admin).json()["status"] == "failed"

    def unavailable(_):
        raise OSError("queue unavailable")

    monkeypatch.setattr(worker.workflow_task, "delay", unavailable)
    base = f"/api/v1/tickets/{ticket_id}/workflows"
    assert api.post(base, headers=admin).status_code == 503
    history = api.get(base, headers=admin).json()
    failed_queue = next(item for item in history if item["error"] == "Unable to queue workflow")
    assert [
        event["action"]
        for event in api.get(base + "/" + failed_queue["id"] + "/events", headers=admin).json()
    ] == ["created", "queue_failed"]
