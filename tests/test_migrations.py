from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import get_settings


def test_automatic_recovery_migration_preserves_manual_history(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'recoveries.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "0008")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO organizations (id, name) VALUES ('org', 'test')"))
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, email, password_hash, role) VALUES ('user', 'org', 'test@example.com', 'hash', 'admin')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO job_recoveries (id, organization_id, requested_by_id, kind, job_id, previous_status, status, created_at) VALUES ('recovery', 'org', 'user', 'documents', 'doc', 'failed', 'enqueued', '2026-01-01')"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT requested_by_id, \"trigger\" FROM job_recoveries WHERE id = 'recovery'")
        ).one()
        assert row == ("user", "manual")
    engine.dispose()
    get_settings.cache_clear()


def test_session_version_migration_preserves_existing_user(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'sessions.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "0007")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO organizations (id, name) VALUES ('org', 'test')"))
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, email, password_hash, role) VALUES ('user', 'org', 'test@example.com', 'hash', 'admin')"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT token_version FROM users WHERE id = 'user'")
            ).scalar_one()
            == 0
        )
    engine.dispose()
    get_settings.cache_clear()


def test_migration_preserves_percent_in_database_url(tmp_path, monkeypatch):
    database_path = tmp_path / "database%name.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    assert database_path.is_file()
    get_settings.cache_clear()


def test_nomic_migration_preserves_existing_chunks(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "0002")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO organizations (id, name) VALUES ('org', 'test')"))
        connection.execute(
            text(
                "INSERT INTO documents (id, organization_id, filename, content, status, created_at) VALUES ('doc', 'org', 'test.txt', X'61', 'ready', '2026-01-01')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO document_chunks (id, organization_id, document_id, page, position, content, embedding) VALUES ('chunk', 'org', 'doc', 1, 0, 'original', '[1,2]')"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT content, embedding, embedding_768, embedding_model FROM document_chunks WHERE id = 'chunk'"
            )
        ).one()
        assert row.content == "original"
        assert row.embedding == "[1,2]"
        assert row.embedding_768 is None
        assert row.embedding_model is None
    engine.dispose()
    get_settings.cache_clear()
