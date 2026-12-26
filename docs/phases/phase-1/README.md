# Phase 1: Vertical slice

## Authentication and tickets

- Added organization registration, Argon2 password hashing, short-lived JWT login, and organization-scoped ticket creation and retrieval.
- Added an Alembic migration and API tests for authentication, duplicate registration rollback, validation, token expiry, and cross-tenant reads.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, `python -m alembic upgrade head`, and `python -m alembic check`.
- Results: three tests passed; a clean SQLite migration and metadata check passed. The test client emits a third-party deprecation warning.
- Concepts: tenant ownership is derived from the authenticated database user, and tenant filters are part of the ticket query.
- Limitations: PostgreSQL and Docker were not tested. Login rate limiting, revocation, invitations, and role management are not implemented. This is not production-ready.
- Next: background ingestion, tenant-scoped vector retrieval, and cited answers.
