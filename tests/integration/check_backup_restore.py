"""Run a backup/restore drill against a disposable local PostgreSQL container only."""

import os
import subprocess
import time
from secrets import token_urlsafe
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Document, DocumentChunk, Organization, Ticket, User

IMAGE = (
    "pgvector/pgvector:pg17@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"
)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def main():
    if os.environ.get("SUPPORTFLOW_BACKUP_TEST") != "1":
        raise RuntimeError("Set SUPPORTFLOW_BACKUP_TEST=1 to create disposable test containers")
    name = "sf-backup-test-" + uuid4().hex[:8]
    password = token_urlsafe(24)
    child_env = {**os.environ, "POSTGRES_PASSWORD": password, "PGPASSWORD": password}
    source = None
    restored = None
    started = False
    try:
        run(
            "docker",
            "run",
            "--rm",
            "-d",
            "--name",
            name,
            "-p",
            "127.0.0.1::5432",
            "--tmpfs",
            "/var/lib/postgresql/data",
            "-e",
            "POSTGRES_USER=sf_test",
            "-e",
            "POSTGRES_PASSWORD",
            "-e",
            "POSTGRES_DB=supportflow_test",
            IMAGE,
            env=child_env,
            stdout=subprocess.DEVNULL,
        )
        started = True
        for _ in range(60):
            ready = subprocess.run(
                ["docker", "exec", name, "pg_isready", "-U", "sf_test", "-d", "supportflow_test"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Disposable database did not become ready")
        port_output = subprocess.check_output(
            ["docker", "port", name, "5432/tcp"], text=True
        ).strip()
        port = int(port_output.rsplit(":", 1)[1])
        url = URL.create(
            "postgresql+psycopg",
            username="sf_test",
            password=password,
            host="127.0.0.1",
            port=port,
            database="supportflow_test",
        )
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["JWT_SECRET"] = token_urlsafe(48)
        os.environ["EMBEDDING_DIMENSIONS"] = "768"
        os.environ["EMBEDDING_REQUEST_DIMENSIONS"] = "768"
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        source = create_engine(url)
        with Session(source) as db:
            org = Organization(name="Synthetic backup test")
            db.add(org)
            db.flush()
            user = User(
                organization_id=org.id,
                email=f"backup-{uuid4().hex}@example.test",
                password_hash="unused-test-hash",
            )
            db.add(user)
            db.flush()
            ticket = Ticket(
                organization_id=org.id,
                created_by_id=user.id,
                title="Synthetic ticket",
                description="Synthetic data",
            )
            document = Document(
                organization_id=org.id,
                filename="synthetic.txt",
                content=b"synthetic",
                status="ready",
            )
            db.add_all([ticket, document])
            db.flush()
            db.add(
                DocumentChunk(
                    organization_id=org.id,
                    document_id=document.id,
                    page=1,
                    position=0,
                    content="synthetic",
                    embedding_768=[0.1] * 768,
                    embedding_model="test-model",
                )
            )
            db.commit()
            ticket_id, document_id, org_id = ticket.id, document.id, org.id
        docker_exec = ["docker", "exec", "-e", "PGPASSWORD", name]
        run(
            *docker_exec,
            "pg_dump",
            "-U",
            "sf_test",
            "-Fc",
            "-d",
            "supportflow_test",
            "-f",
            "/tmp/supportflow-test.dump",
            env=child_env,
        )
        run(*docker_exec, "createdb", "-U", "sf_test", "supportflow_restore", env=child_env)
        run(
            *docker_exec,
            "pg_restore",
            "-U",
            "sf_test",
            "--no-owner",
            "--no-privileges",
            "-d",
            "supportflow_restore",
            "/tmp/supportflow-test.dump",
            env=child_env,
        )
        restored = create_engine(url.set(database="supportflow_restore"))
        with Session(restored) as db:
            assert db.get(Ticket, ticket_id).organization_id == org_id
            assert db.get(Document, document_id).content == b"synthetic"
            chunk = db.scalar(select(DocumentChunk).where(DocumentChunk.document_id == document_id))
            assert chunk is not None and len(chunk.embedding_768) == 768
            assert abs(float(chunk.embedding_768[0]) - 0.1) < 0.0001
            expected_head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
            assert (
                db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == expected_head
            )
        print(
            "PASS: clean migrations, PostgreSQL backup and restore, tenant data, and pgvector content"
        )
    finally:
        if source is not None:
            source.dispose()
        if restored is not None:
            restored.dispose()
        get_settings.cache_clear()
        if started:
            subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
