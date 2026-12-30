"""Orchestrate an opt-in worker-crash drill using disposable Compose services."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import httpx


def main():
    if os.environ.get("SUPPORTFLOW_CRASH_DRILL") != "1":
        raise RuntimeError("Set SUPPORTFLOW_CRASH_DRILL=1 for the disposable crash drill")
    project = "sf-crashtest-" + uuid4().hex[:8]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="sf-crash-drill-") as temp_dir:
        env_file = Path(temp_dir) / "empty.env"
        env_file.touch()
        child_env = {
            **os.environ,
            "SF_BROWSER_TEST_PASSWORD": token_urlsafe(24),
            "SF_BROWSER_TEST_JWT": token_urlsafe(48),
            "SF_BROWSER_AI_KEY": token_urlsafe(24),
            "SF_BROWSER_HOST_PORT": str(port),
            "SF_BROWSER_AI_BASE_URL": "http://fake-provider:8080/v1",
            "SF_AUTO_RECOVERY_ENABLED": "true",
            "SF_RECOVERY_STALE_SECONDS": "60",
            "SF_CRASH_TEST": "1",
            "SF_CRASH_TEST_PROJECT": project,
            "SF_CRASH_TEST_ENV_FILE": str(env_file),
            "SF_CRASH_TEST_APP": f"http://127.0.0.1:{port}",
        }
        compose = [
            "docker",
            "compose",
            "--env-file",
            str(env_file),
            "-p",
            project,
            "-f",
            "tests/browser/compose.live.yml",
            "--profile",
            "recovery-test",
        ]

        def run(*args):
            subprocess.run([*compose, *args], env=child_env, check=True, stdout=subprocess.DEVNULL)

        try:
            run("up", "-d", "--wait", "db", "redis", "fake-provider")
            run("run", "--rm", "--build", "api", "alembic", "upgrade", "head")
            run("up", "-d", "--build", "api", "worker", "scheduler", "recovery-worker")
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                try:
                    if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.5)
            else:
                raise RuntimeError("Disposable test API did not become ready")
            subprocess.run(
                [sys.executable, "tests/integration/check_worker_crash.py"],
                env=child_env,
                check=True,
            )
        finally:
            run("down", "--remove-orphans")


if __name__ == "__main__":
    main()
