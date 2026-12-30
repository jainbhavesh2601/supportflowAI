"""Manual destructive-to-test-container check; use only the disposable recovery-test stack."""

import os
import re
import subprocess
import time
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import httpx


def main():
    project = os.environ.get("SF_CRASH_TEST_PROJECT", "")
    env_file = os.environ.get("SF_CRASH_TEST_ENV_FILE", "")
    app = os.environ.get("SF_CRASH_TEST_APP", "http://127.0.0.1:18777")
    if (
        os.environ.get("SF_CRASH_TEST") != "1"
        or not re.fullmatch(r"sf-crashtest-[a-f0-9]{8}", project)
        or not Path(env_file).is_file()
        or not re.fullmatch(r"http://127\.0\.0\.1:\d+", app)
    ):
        raise RuntimeError(
            "A disposable sf-crashtest project, local app, and explicit opt-in are required"
        )
    compose = [
        "docker",
        "compose",
        "--env-file",
        env_file,
        "-p",
        project,
        "-f",
        "tests/browser/compose.live.yml",
    ]
    published = subprocess.check_output([*compose, "port", "api", "8000"], text=True).strip()
    if app != f"http://{published}":
        raise RuntimeError("The API URL does not match the disposable Compose project")
    verify = (
        "from app.config import get_settings; from sqlalchemy.engine import make_url; "
        "s=get_settings(); u=make_url(s.database_url); "
        "assert u.host=='db' and u.database=='supportflow_test'; "
        "assert s.ai_base_url=='http://fake-provider:8080/v1' and s.auto_recovery_enabled"
    )
    subprocess.run([*compose, "exec", "-T", "api", "python", "-c", verify], check=True)
    email = f"crash-{uuid4().hex}@example.test"
    password = token_urlsafe(24)
    with httpx.Client(base_url=app, timeout=10) as api:
        response = api.post(
            "/api/v1/auth/register",
            json={"organization": "test", "email": email, "password": password},
        )
        response.raise_for_status()
        response = api.post("/api/v1/auth/login", json={"email": email, "password": password})
        response.raise_for_status()
        auth = {"Authorization": "Bearer " + response.json()["access_token"]}
        response = api.post(
            "/api/v1/documents",
            headers=auth,
            files={"file": ("test.txt", b"Synthetic crash recovery test.", "text/plain")},
        )
        response.raise_for_status()
        job_id = response.json()["id"]
        for _ in range(200):
            state = api.get(f"/api/v1/documents/{job_id}", headers=auth).json()["status"]
            if state == "processing":
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("The test worker did not claim the document")
        subprocess.run([*compose, "kill", "-s", "SIGKILL", "worker"], check=True)
        advance = (
            "import sys; from datetime import UTC, datetime, timedelta; "
            "from sqlalchemy import text; from app.db import get_engine; "
            "db=get_engine().begin(); c=db.__enter__(); "
            "r=c.execute(text('UPDATE documents SET processing_started_at=:age WHERE id=:id AND status=:state'), "
            "{'age':datetime.now(UTC)-timedelta(hours=2),'id':sys.argv[1],'state':'processing'}); "
            "assert r.rowcount==1; db.__exit__(None,None,None)"
        )
        subprocess.run([*compose, "exec", "-T", "api", "python", "-c", advance, job_id], check=True)
        subprocess.run([*compose, "up", "-d", "worker"], check=True)
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            response = api.get(f"/api/v1/documents/{job_id}", headers=auth)
            response.raise_for_status()
            state = response.json()["status"]
            if state == "failed":
                raise RuntimeError("Recovered document failed")
            if state == "ready":
                break
            time.sleep(2)
        else:
            raise RuntimeError("Automatic recovery did not complete in time")
        response = api.get(f"/api/v1/jobs/documents/{job_id}/recoveries", headers=auth)
        response.raise_for_status()
        records = response.json()
        if not any(
            record["trigger"] == "automatic" and record["status"] == "enqueued"
            for record in records
        ):
            raise RuntimeError("Automatic recovery was not recorded")
    print(
        "PASS: forced disposable worker crash, scheduled recovery, completed ingestion, and audit history"
    )


if __name__ == "__main__":
    main()
