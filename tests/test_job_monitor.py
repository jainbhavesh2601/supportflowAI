from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from sqlalchemy.orm import Session

from app.models import Document, TicketAnalysis, User


def account(api, email):
    password = token_urlsafe(24)
    payload = {"organization": email, "email": email, "password": password}
    user = api.post("/api/v1/auth/register", json=payload).json()
    token = api.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
        "access_token"
    ]
    return user, {"Authorization": f"Bearer {token}"}


def test_job_monitor_is_admin_only_tenant_scoped_and_reports_stale_work(client):
    api, engine = client
    first, first_auth = account(api, "first@example.test")
    second, second_auth = account(api, "second@example.test")
    viewer, viewer_auth = account(api, "viewer@example.test")
    old = datetime.now(UTC) - timedelta(hours=2)
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.get(User, viewer["id"]).role = "viewer"
        db.add_all(
            [
                Document(
                    organization_id=first["organization_id"],
                    filename="private.txt",
                    content=b"secret content",
                    status="queued",
                    queued_at=old,
                    created_at=old,
                ),
                Document(
                    organization_id=first["organization_id"],
                    filename="legacy.txt",
                    content=b"secret content",
                    status="processing",
                    processing_started_at=old,
                    active_attempt_id=None,
                    created_at=old + timedelta(seconds=1),
                ),
                Document(
                    organization_id=first["organization_id"],
                    filename="failed.txt",
                    content=b"secret content",
                    status="failed",
                    created_at=old + timedelta(seconds=2),
                ),
                Document(
                    organization_id=first["organization_id"],
                    filename="fresh.txt",
                    content=b"secret content",
                    status="queued",
                    queued_at=now,
                    created_at=now,
                ),
                Document(
                    organization_id=second["organization_id"],
                    filename="other.txt",
                    content=b"other",
                    status="failed",
                    created_at=now,
                ),
            ]
        )
        db.commit()
    assert api.get("/api/v1/jobs/documents").status_code == 401
    assert api.get("/api/v1/jobs/documents", headers=viewer_auth).status_code == 403
    response = api.get("/api/v1/jobs/documents?stale_only=true", headers=first_auth)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    page = response.json()
    assert page["total"] == 2 and page["stale_after_seconds"] == 3600
    assert [job["recovery_eligible"] for job in page["items"]] == [False, True]
    assert all(job["stale"] for job in page["items"])
    assert "secret" not in response.text and "filename" not in response.text
    failed = api.get("/api/v1/jobs/documents?status=failed", headers=first_auth).json()
    assert failed["total"] == 1 and failed["items"][0]["recovery_eligible"]
    assert (
        api.get("/api/v1/jobs/documents?limit=1&offset=1", headers=first_auth).json()["total"] == 4
    )
    assert api.get("/api/v1/jobs/documents", headers=second_auth).json()["total"] == 1
    assert api.get("/api/v1/jobs/documents?status=unknown", headers=first_auth).status_code == 422
    assert api.get("/api/v1/jobs/documents?limit=101", headers=first_auth).status_code == 422
    assert api.get("/api/v1/jobs/unknown", headers=first_auth).status_code == 422


def test_job_monitor_supports_analysis_and_workflow_categories(client):
    api, engine = client
    user, auth = account(api, "first@example.test")
    ticket = api.post(
        "/api/v1/tickets", headers=auth, json={"title": "private", "description": "details"}
    ).json()
    with Session(engine) as db:
        db.add(
            TicketAnalysis(
                organization_id=user["organization_id"],
                ticket_id=ticket["id"],
                requested_by_id=user["id"],
                ticket_title="private",
                ticket_description="details",
                model="test",
                status="failed",
            )
        )
        db.commit()
    analyses = api.get("/api/v1/jobs/analyses?status=failed", headers=auth).json()
    assert analyses["total"] == 1 and analyses["items"][0]["recovery_eligible"]
    assert analyses["items"][0]["ticket_id"] == ticket["id"]
    assert "private" not in str(analyses)
    assert api.get("/api/v1/jobs/workflows", headers=auth).json()["total"] == 0
