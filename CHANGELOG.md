# Changelog

## Unreleased — demonstration

- Add an administrator-only, tenant-scoped job monitoring API with status and stale-work filters.
- Show recent ticket analyses and add an on-demand analysis control in the workspace.
- Add an architecture diagram and concise interview explanation; correct invitation and analysis documentation.
- Add a self-contained worker-crash recovery drill to integration CI.
- Add a disposable PostgreSQL backup-and-restore drill and run it in the integration CI job.
- Pin supplied container images by digest and add a CI image build and smoke check.
- Add opt-in background analysis for newly created tickets with explicit queue outcomes.
- Add administrator-only, tenant-scoped audit history for key account, ticket, document, and membership actions.
- Apply a configurable general rate limit to versioned API routes without a specialized limit.
- Add opt-in, bounded automatic recovery for stalled background jobs with an independent recovery worker and audit records.
- Add a tenant-scoped, paginated document library with status filtering to the API and workspace.
- Pin runtime, development, and build dependencies with hashes; install them in Docker and CI.
- Add account-wide session revocation on logout and a database migration; existing tokens require a new login.
- Display source excerpts alongside citations for human review; add a disposable browser-to-worker acceptance environment and JavaScript syntax checks.
- Added a same-origin demonstration workspace for authentication, tickets, document ingestion, and reviewed AI drafts with citations.

## Unreleased

- Established the phased project plan and repository conventions.
- Added a FastAPI liveness skeleton, project dependencies, container configuration, CI checks, and a liveness test. Container startup is not yet verified.
- Added organization registration, password hashing, JWT login, tenant-scoped ticket creation and retrieval, and an initial Alembic migration.
- Added bounded PDF/text upload and extraction, document status, chunk storage, configurable embeddings, and a Celery ingestion worker with transient retry handling.
- Added tenant-scoped vector retrieval and a draft-answer endpoint with validated source citations; live infrastructure and provider verification remain outstanding.
- Added optional embedding dimension requests and local Ollama configuration guidance.
- Added 768-dimensional Nomic embedding storage while preserving legacy vectors and isolating retrieval by embedding model.
- Added ticket listing, status filters, sorting, pagination, editing, and editor-only ticket writes.
- Added queued, schema-validated ticket analysis for category, priority, sentiment, and summary with tenant-scoped execution history and failure states.
- Added single-use expiring organization invitations, member listing and role changes, and viewer restrictions on document uploads and AI requests.
- Fixed migration connections for percent-encoded database passwords. Added a Compose worker and a separate Docker-to-host AI URL setting; verified an isolated Compose flow with local Ollama.
- Added review-only classify/retrieve/draft workflows, configurable escalation rules, administrator review for escalations, and tenant-scoped audit events.
- Added a readiness endpoint that checks database access, Alembic migration heads, and Redis availability.
- Added shared Redis-backed limits for authentication, invitations, uploads, and AI requests, with fail-closed behavior when Redis is unavailable.
- Added isolated PostgreSQL/Redis integration tests to CI and configurable Redis rate-limit key prefixes.
- Added administrator-triggered recovery for failed or stale jobs, attempt fencing, and recovery audit records. Queue errors now return job or recovery identifiers for follow-up.
- Reduced login timing differences for unknown accounts and shortened invitation-consumption transactions.
- Added deployment and operations guidance, a localhost-only Compose API binding, and an API readiness health check.
