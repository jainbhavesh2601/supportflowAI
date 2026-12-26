# Phase 0: Foundation

Establish project guidance, a phased plan, repository hygiene, a FastAPI liveness skeleton, container configuration, and CI. Database integration, worker, and migrations belong to later milestones.

## Verification and limitations

- `pytest -q`: one liveness test passed; a Starlette TestClient deprecation warning remains.
- `ruff check .` and `ruff format --check .`: passed.
- `python -m pip_audit`: no known vulnerabilities in audited dependencies; the local project itself is not published and was skipped.
- `docker compose config --no-env-resolution --quiet`: passed with a temporary placeholder environment variable. Container startup could not be verified because Docker Desktop reported that its daemon could not start.
- CI has been configured but has not run in a hosted repository. The foundation's container startup verification remains outstanding.

The checks required an approved execution outside the sandbox because Python could not start inside it. The next phase is the tenant-scoped authentication and ticket-to-answer vertical slice, after container infrastructure can be verified.
