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
