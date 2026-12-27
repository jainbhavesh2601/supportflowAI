# Phase 2: Ticket management and access

## Ticket listing and editing

- Added tenant-scoped ticket listing with status filters, stable sorting, and bounded pagination; added validated ticket updates and role checks for writes.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and a synthetic API test against isolated PostgreSQL after running migrations.
- Results: 22 tests passed. PostgreSQL tests passed migration, sorting, filtering, pagination, tenant isolation, and viewer access checks. Third-party TestClient and Alembic configuration deprecation warnings remain.
- Concepts: pagination applies tenant and status filters before counting; `admin` and `agent` roles can write tickets, while `viewer` is read-only for tickets.
- Limitations at this point: role assignment and invitations did not yet have management endpoints. The role check applied to ticket writes only.
- Next: ticket analysis and controlled workflows.

## Background ticket analysis

- Added an on-request Celery analysis job for category, priority, sentiment, and summary. Each execution records a ticket snapshot, model, status, and validated output; history is tenant-scoped.
- Commands: `ruff check . --fix`, `ruff format app tests migrations`, `python -m pytest -q`, a clean PostgreSQL migration, and a synthetic end-to-end analysis test using isolated PostgreSQL and Redis containers and local Ollama.
- Results: local Llama produced a schema-valid analysis, and the queued analysis, saved result, and cross-tenant denial passed against PostgreSQL and Redis. The automated suite covers invalid model output, failure status, retry behavior, and queue failure.
- Concepts: classification output is constrained to known values and is advisory; retaining the input snapshot shows which ticket revision was analyzed.
- Limitations: analysis is requested via an endpoint rather than automatically on ticket creation; output may be inaccurate. Human approval, escalation, and worker-crash recovery remain outstanding. The user's configured PostgreSQL and Redis hostnames still require the appropriate Compose network or host-side configuration.
- Next: complete access management and controlled approval/escalation workflows.

## Invitations and role management

- Added administrator-created, 24-hour single-use invitations; recipients choose their own password. Added tenant-scoped member listing and agent/viewer role changes, plus viewer restrictions on document uploads and AI requests. No messages are sent.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and a clean PostgreSQL migration and synthetic concurrent-invitation test.
- Results: 28 tests passed. Isolated PostgreSQL tests passed migration and metadata checks, concurrent single-use redemption, and immediately enforced role changes.
- Concepts: invitation tokens are stored as hashes and consumed atomically; tenant filtering applies to member management and data access.
- Limitations: the initial administrator cannot be changed or transferred; invitation revocation and rate limiting are not implemented. Automated analysis at ticket creation, human approval, and escalation remain outstanding.
- Next: controlled approval and escalation workflows, followed by operational hardening.

## Compose integration and migration fix

- Fixed Alembic handling of percent-encoded database URLs, added a Compose worker, and added `DOCKER_AI_BASE_URL` for Ollama running on the host. The local `.env` was configured with Nomic's 768 dimensions and the Docker-to-host Ollama address.
- Commands: `docker compose config --quiet`, isolated `docker compose up --build -d`, `alembic upgrade head`, `alembic check`, a synthetic API/worker integration script, `ruff check .`, `ruff format --check .`, `python -m pytest -q`, and `python -m pip_audit`.
- Results: the isolated Compose stack passed clean PostgreSQL migrations, invitation and role checks, Redis/Celery ingestion and analysis, cited local Ollama answers, and cross-tenant denial. The migration regression suite passed with encoded URL characters.
- Concepts: container `localhost` points at the container; host Ollama requires a reachable host address. Percent-encoded URL characters must reach the SQLAlchemy engine unchanged.
- Limitations: tests used a temporary database, not the user's persistent database. The user must run the documented migration before starting their persistent worker. Automated analysis on ticket creation, approval, escalation, and operational hardening remain outstanding.
- Next: controlled approval and escalation workflows.
