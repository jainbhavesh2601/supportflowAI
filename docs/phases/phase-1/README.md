# Phase 1: Vertical slice

## Authentication and tickets

- Added organization registration, Argon2 password hashing, short-lived JWT login, and organization-scoped ticket creation and retrieval.
- Added an Alembic migration and API tests for authentication, duplicate registration rollback, validation, token expiry, and cross-tenant reads.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, `python -m alembic upgrade head`, and `python -m alembic check`.
- Results: three tests passed; a clean SQLite migration and metadata check passed. The test client emits a third-party deprecation warning.
- Concepts: tenant ownership is derived from the authenticated database user, and tenant filters are part of the ticket query.
- Limitations: PostgreSQL and Docker were not tested. Login rate limiting, revocation, invitations, and role management are not implemented. This is not production-ready.
- Next: background ingestion, tenant-scoped vector retrieval, and cited answers.

## Document ingestion

- Added upload/status endpoints, bounded text and PDF extraction, chunk metadata, a configurable embedding client, and a Celery worker with failure states and transient retries.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, `python -m alembic upgrade head`, `python -m alembic check`, `ruff check .`, and `ruff format --check .`.
- Results: 11 tests passed with one third-party warning; clean SQLite migrations and lint/format checks passed. Tests substitute the queue and embedding provider; the retry test runs Celery eagerly.
- Concepts: each document and chunk retains its organization; embeddings are checked for finite values and the expected dimension before storage.
- Limitations: live Redis, PostgreSQL/pgvector, PDF extraction from a real fixture, and hosted embeddings have not been tested. A worker crash can leave a job in `processing`. Provider calls can incur charges.
- Next: tenant-scoped vector retrieval and validated cited answers.
