# Phase 2: Ticket management and access

## Ticket listing and editing

- Added tenant-scoped ticket listing with status filters, stable sorting, and bounded pagination; added validated ticket updates and role checks for writes.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and a synthetic API test against isolated PostgreSQL after running migrations.
- Results: 22 tests passed. PostgreSQL tests passed migration, sorting, filtering, pagination, tenant isolation, and viewer access checks. Third-party TestClient and Alembic configuration deprecation warnings remain.
- Concepts: pagination applies tenant and status filters before counting; `admin` and `agent` roles can write tickets, while `viewer` is read-only for tickets.
- Limitations: role assignment and invitations do not yet have management endpoints. This role check currently applies to ticket writes only.
- Next: ticket analysis and controlled workflows.

## Background ticket analysis

- Added an on-request Celery analysis job for category, priority, sentiment, and summary. Each execution records a ticket snapshot, model, status, and validated output; history is tenant-scoped.
- Commands: `ruff check . --fix`, `ruff format app tests migrations`, `python -m pytest -q`, a clean PostgreSQL migration, and a synthetic end-to-end analysis test using isolated PostgreSQL and Redis containers and local Ollama.
- Results: local Llama produced a schema-valid analysis, and the queued analysis, saved result, and cross-tenant denial passed against PostgreSQL and Redis. The automated suite covers invalid model output, failure status, retry behavior, and queue failure.
- Concepts: classification output is constrained to known values and is advisory; retaining the input snapshot shows which ticket revision was analyzed.
- Limitations: analysis is requested via an endpoint rather than automatically on ticket creation; output may be inaccurate. Human approval, escalation, invitations, role management, and worker-crash recovery remain outstanding. The user's configured PostgreSQL and Redis hostnames still require the appropriate Compose network or host-side configuration.
- Next: complete access management and controlled approval/escalation workflows.
