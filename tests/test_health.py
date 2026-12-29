from fastapi.testclient import TestClient

from app.main import app


def test_liveness():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_dependencies(monkeypatch):
    monkeypatch.setattr("app.health.database_state", lambda: (True, True))
    monkeypatch.setattr("app.health.redis_ready", lambda: True)
    response = TestClient(app).get("/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "migrations": "ok", "redis": "ok"},
    }
    assert response.headers["cache-control"] == "no-store"


def test_readiness_fails_when_schema_or_redis_unavailable(monkeypatch):
    monkeypatch.setattr("app.health.database_state", lambda: (True, False))
    monkeypatch.setattr("app.health.redis_ready", lambda: False)
    response = TestClient(app).get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {
        "database": "ok",
        "migrations": "not_ready",
        "redis": "unavailable",
    }


def test_database_readiness_checks_migration_heads(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from app import health
    from app.config import get_settings

    url = f"sqlite:///{(tmp_path / 'health.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    get_settings.cache_clear()
    engine = create_engine(url)
    monkeypatch.setattr(health, "get_engine", lambda: engine)
    assert health.database_state() == (True, False)
    command.upgrade(Config("alembic.ini"), "head")
    assert health.database_state() == (True, True)
    engine.dispose()
    get_settings.cache_clear()
