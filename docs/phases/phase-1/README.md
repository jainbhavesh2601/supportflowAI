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
- Limitations: live Redis, PostgreSQL/pgvector, and hosted embeddings have not been tested. A worker crash can leave a job in `processing`. Provider calls can incur charges.
- Next: tenant-scoped vector retrieval and validated cited answers.

## Retrieval and answer draft

- Added a ticket draft-answer endpoint with tenant-filtered vector retrieval, validated structured model output, and citations limited to retrieved chunks. Drafts are not sent to customers.
- Commands: `ruff check .`, `ruff format --check .`, `python -m pytest -q`, and `python -m pip_audit`.
- Results: 16 local tests passed with one third-party deprecation warning. PostgreSQL query compilation passed; it was not run against PostgreSQL. Dependency audit reported no known vulnerabilities in audited packages and skipped this unpublished project.
- Concepts: citation identifiers are checked against the retrieved set; this is not proof that an answer is factually supported, so human review remains necessary.
- Limitations: Redis, PostgreSQL/pgvector, hosted embeddings, and answer generation have not been tested end to end. The endpoint runs provider requests synchronously, with no execution history or approval workflow. Docker verification is deferred.
- Next: run the complete vertical slice against PostgreSQL, Redis, and an approved provider; then add ticket management and controlled workflows.

## Ollama configuration

- Added an optional 1,536-dimension embedding request and documented local Ollama configuration without an OpenAI key. Existing embedding data is unchanged; switching models requires a clean index or deliberate re-embedding.
- Commands: `ruff check .`, `ruff format --check .`, `python -m pytest -q`, and a read-only request to Ollama's model list.
- Results: 17 tests passed; lint and formatting passed. One third-party test-client deprecation warning remains.
- The Ollama server was reachable, but listed no installed models. No inference or model download was performed; PostgreSQL and Redis integration remain unverified.

## Nomic and end-to-end verification

- Added a nullable 768-dimensional vector column and embedding model identity. The migration retains legacy 1,536-dimensional vectors; vectors without a recorded model are excluded from retrieval.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, Alembic upgrades against isolated SQLite and PostgreSQL databases, and a synthetic end-to-end test using temporary PostgreSQL/pgvector and Redis containers plus local Ollama.
- Results: 20 automated tests passed; isolated PostgreSQL migration preserved a legacy vector. The synthetic integration test passed registration, ticket creation, queued ingestion, 768-dimensional vector storage, tenant/model-scoped retrieval, and a cited Ollama draft.
- Concepts: vectors from different models cannot safely be compared; unknown legacy vectors remain intact but are not retrieved.
- Limitations: the user's configured PostgreSQL and Redis addresses currently use Compose-only hostnames, so direct Windows-hosted connections failed. Compose startup, human approval workflow, rate limiting, and crash recovery remain unverified or unimplemented.
- Next: ticket management, filtering, pagination, and access controls.
