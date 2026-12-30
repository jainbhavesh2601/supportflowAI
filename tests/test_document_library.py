from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from sqlalchemy.orm import Session

from app.models import Document, User


def test_document_library_scopes_filters_and_paginates(client):
    api, engine = client
    password = token_urlsafe(24)

    def account(email):
        registered = api.post(
            "/api/v1/auth/register",
            json={"organization": email, "email": email, "password": password},
        ).json()
        token = api.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
            "access_token"
        ]
        return registered, {"Authorization": f"Bearer {token}"}

    first, first_auth = account("first@example.test")
    second, second_auth = account("second@example.test")
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add_all(
            [
                Document(
                    organization_id=first["organization_id"],
                    filename=f"doc-{index}.txt",
                    content=b"private content",
                    status="ready" if index < 2 else "failed",
                    created_at=now + timedelta(seconds=index),
                )
                for index in range(3)
            ]
            + [
                Document(
                    organization_id=second["organization_id"],
                    filename="other.txt",
                    content=b"other organization",
                    status="ready",
                )
            ]
        )
        db.get(User, first["id"]).role = "viewer"
        db.commit()
    assert api.get("/api/v1/documents").status_code == 401
    page = api.get("/api/v1/documents?limit=1&offset=1", headers=first_auth).json()
    assert page["total"] == 3 and page["items"][0]["filename"] == "doc-1.txt"
    assert "content" not in page["items"][0]
    ready = api.get("/api/v1/documents?status=ready", headers=first_auth).json()
    assert ready["total"] == 2
    assert [item["filename"] for item in ready["items"]] == ["doc-1.txt", "doc-0.txt"]
    other = api.get("/api/v1/documents", headers=second_auth).json()
    assert other["total"] == 1 and other["items"][0]["filename"] == "other.txt"
    assert api.get("/api/v1/documents?status=unknown", headers=first_auth).status_code == 422
    assert api.get("/api/v1/documents?limit=101", headers=first_auth).status_code == 422
