# Phase 4: Operational hardening

## Dependency readiness

- Added `/ready` checks for database connectivity, current Alembic migration heads, and Redis connectivity. `/health` remains a liveness check.
- Files changed: readiness module and route, health tests, README, changelog, and plan.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, and `python -m pytest -q`.
- Results: 39 tests passed, including a real SQLite migration-state check; one third-party TestClient deprecation warning remains.
- Concepts: liveness checks whether the process responds; readiness reports whether the database, schema, and broker dependencies are usable.
- Limitations: readiness does not verify the worker, AI provider, or deployment routing. PostgreSQL/Redis integration will be checked separately.
- Next: shared request limits and additional operational hardening.
