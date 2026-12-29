# Phase 4: Operational hardening

Final local checks: `ruff check .` and `ruff format --check .` passed; the default pytest run passed 51 tests and skipped four opt-in integration tests. All four integration tests passed separately against disposable PostgreSQL and Redis. `pip-audit` found no known vulnerabilities in published dependencies; the local project itself could not be audited through PyPI. `docker compose config --quiet` passed. Hosted CI has not yet run, and one third-party TestClient deprecation warning remains.

## Dependency readiness

- Added `/ready` checks for database connectivity, current Alembic migration heads, and Redis connectivity. `/health` remains a liveness check.
- Files changed: readiness module and route, health tests, README, changelog, and plan.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, and `python -m pytest -q`.
- Results: 39 tests passed, including a real SQLite migration-state check; one third-party TestClient deprecation warning remains.
- Concepts: liveness checks whether the process responds; readiness reports whether the database, schema, and broker dependencies are usable.
- Limitations: readiness does not verify the worker, AI provider, or deployment routing. PostgreSQL/Redis integration will be checked separately.
- Next: shared request limits and additional operational hardening.

## Shared request limits

- Added configurable Redis-backed fixed-window limits for login, registration and invitation operations, uploads, and ticket AI requests. Excess requests return 429; Redis failure returns 503 for protected operations.
- Files changed: rate-limit middleware, application lifecycle and configuration, test fixture and rate-limit tests, README, changelog, and example configuration.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and an isolated PostgreSQL/Redis integration test.
- Results: 42 tests passed. The real-service test verified migration readiness, Redis counters shared across separate API client sessions, window expiry, and fail-closed behavior. One third-party TestClient deprecation warning remains.
- Concepts: Redis makes limits shared across API workers; untrusted forwarded headers are not read by the middleware. Reverse proxy trust must still be configured correctly at the server and proxy.
- Limitations: limits are per client address for selected routes, so shared networks share a quota and other endpoints remain unthrottled. Readiness does not prove worker or AI-provider health.
- Next: background-job recovery and deployment hardening.

## Administrator job recovery

- Added attempt ownership fencing and administrator-triggered recovery for failed or stale documents, ticket analyses, and controlled workflows. Added recovery history and job timestamps; initial queue failures now include an identifier for status checks.
- Files changed: worker and workflow task code, job lease and recovery API modules, models and schemas, migration, rate-limit policy, unit and integration tests, README, and configuration documentation.
- Commands: `ruff check . --fix`, `ruff format app tests migrations`, `python -m pytest -q`, `python -m pytest tests/integration -q` with isolated services, and a synthetic PostgreSQL/Redis/Celery/Ollama background-job test.
- Results: 50 unit tests passed with four integration tests skipped by default. Four real PostgreSQL/Redis integration tests passed, including simultaneous recovery requests, a delayed stale worker, and uncertain publish handling. A separate synthetic local-Ollama test passed ingestion, ticket analysis, workflow processing, and administrator recovery. One third-party TestClient deprecation warning remains.
- Concepts: a worker must own the current attempt before committing results or recording failures; an administrator can retry a failed job immediately or an active/queued job after a conservative stale threshold.
- Limitations: recovery requires an administrator and does not run automatically. A retry may repeat provider calls. Legacy in-flight jobs without attempt metadata cannot be recovered automatically. Old workers must finish or stop before the migration. A real forced worker crash was not tested; the stale-worker condition was simulated.
- Next: deployment hardening and remaining production safeguards.

## Authentication hardening

- Unknown-account logins now perform an Argon2 verification before returning the same generic error; invitation password hashing occurs before consuming the token, reducing the time the invitation row is locked.
- Files changed: authentication and invitation handlers, password-verification setup, tests, and changelog.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, and `python -m pytest tests/test_auth_tickets.py tests/test_rate_limit.py -q`.
- Results: 18 targeted tests passed; one third-party TestClient deprecation warning remains.
- Concepts: equivalent verification paths reduce account-existence timing differences; expensive hashing should not extend a database row lock unnecessarily.
- Limitations: timing differences are reduced, not mathematically eliminated. Token revocation, broad security auditing, and further deployment hardening remain outstanding.
- Next: deployment guidance and Compose readiness checks.

## Deployment guidance and Compose readiness

- Bound the Compose API to localhost by default, added an API health check based on `/ready`, and documented staging release steps, secrets, proxy trust, backups, monitoring, and recovery.
- Files changed: Compose and example configuration, deployment guide, README, changelog, and plan.
- Commands: `docker compose config --quiet`, an isolated Compose build and migration, a synthetic API/worker/Ollama workflow and retry test, and `docker inspect` of API health.
- Results: the isolated Compose stack passed migration, readiness, rate-limited authentication, ingestion, reviewed workflow, and audited retry checks; Docker reported the API container healthy.
- Concepts: liveness is distinct from readiness; a localhost binding requires an explicitly configured TLS reverse proxy for remote access.
- Limitations: the deployment guide describes a staging baseline and production blockers, not a completed production deployment. Dependencies are not locked. The test used a temporary database and did not migrate the user's persistent database.
- Next: finish outstanding production safeguards, then build and validate the user-facing demonstration.

## Real-service CI coverage

- Added an isolated CI job for PostgreSQL with pgvector and Redis; added opt-in integration tests for migrations, readiness, shared limits, queued ingestion, vector retrieval, and tenant isolation. AI embeddings are substituted in tests only.
- Files changed: CI workflow, integration tests, rate-limit prefix configuration, README, and changelog.
- Commands: `ruff check . --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and `python -m pytest tests/integration -q` with disposable local test services.
- Results: 42 unit tests passed with two integration tests skipped by default; both integration tests passed against disposable PostgreSQL and Redis containers. Hosted CI has not run yet. One third-party TestClient deprecation warning remains.
- Concepts: test infrastructure must use dedicated databases and distinct Redis keys/queues; shared rate-limit instances need a common deployment prefix.
- Limitations: the CI database uses password-free trust only inside its disposable service. Integration tests do not exercise actual AI models or worker-crash recovery.
- Next: background-job recovery and deployment hardening.
