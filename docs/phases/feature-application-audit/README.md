# Application audit history

- Added transactional events for successful registration, login, logout, ticket creation and updates, document uploads, invitation creation and acceptance, and member role changes. Administrators can list their organization's events through `GET /api/v1/audit-events`; the response is not cached.
- Files changed: `app/audit.py`, `app/api/audit.py`, authentication, ticket, document, and membership handlers, models, schemas, migration `0010`, unit and integration tests, README, deployment guide, changelog, and plan.
- Commands: `ruff check .`, `ruff format --check .`, `pytest -q`, and `pytest tests/integration -q` with disposable PostgreSQL and Redis.
- Tests: 64 tests passed and six service tests were skipped in the default run; all six integration tests passed separately. Tests cover administrator authorization, cross-tenant isolation, pagination, content and token exclusion, audit failure rollback, clean migrations, and PostgreSQL audit reads. One third-party TestClient warning remains.
- Concepts: recording events in the same transaction as the action prevents successful changes from being committed without their audit event. Actor and resource identifiers support investigation without copying ticket text or credentials into the event.
- Limitations: this is not complete or tamper-evident audit coverage. Failed logins and other unlisted actions are not recorded; history has no retention controls or external immutable sink. Workflow and recovery history remain separate. The user's persistent database was not migrated; apply `0010` before running this version.
- Next: customer delivery, broader security and audit requirements, and deployment-specific release validation.
