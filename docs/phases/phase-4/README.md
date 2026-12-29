# Phase 4: Operational hardening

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
