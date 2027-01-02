# Administrator job monitor

- Added `GET /api/v1/jobs/{kind}` for administrators to list their organization's documents, analyses, or workflows by status and stale state. Responses include pagination, the configured stale threshold, and a snapshot of manual recovery eligibility; they exclude ticket and document content.
- Files changed: `app/api/jobs.py`, `app/schemas.py`, unit and PostgreSQL integration tests, README, deployment guide, changelog, and plan.
- Commands: `ruff check .`, `ruff format --check .`, `pytest -q`, `pytest tests/integration -q` with disposable PostgreSQL and Redis, and `pip-audit`.
- Results: 71 tests passed with eight integration tests skipped in the default run; all eight integration tests passed separately. Tests cover authorization, tenant isolation, stale and legacy jobs, status filtering, pagination, and PostgreSQL behavior. One third-party TestClient warning remains.
- Concepts: stale status is based on the same configured timeout as manual recovery. A stale legacy processing job without an attempt identifier is visible but not eligible for automatic or manual retry; eligibility can change between viewing and retrying.
- Limitations: this is an administrator API, not a visual dashboard or infrastructure monitoring system. Processing jobs with no start timestamp cannot be classified as stale, and no automatic alerts are sent. The user's persistent database was not touched.
- Next: improve the workspace and deployment-specific monitoring; customer delivery still needs a channel choice.
