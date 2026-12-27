# Phase 2: Ticket management and access

## Ticket listing and editing

- Added tenant-scoped ticket listing with status filters, stable sorting, and bounded pagination; added validated ticket updates and role checks for writes.
- Commands: `ruff check app tests migrations --fix`, `ruff format app tests migrations`, `python -m pytest -q`, and a synthetic API test against isolated PostgreSQL after running migrations.
- Results: 22 tests passed. PostgreSQL tests passed migration, sorting, filtering, pagination, tenant isolation, and viewer access checks. Third-party TestClient and Alembic configuration deprecation warnings remain.
- Concepts: pagination applies tenant and status filters before counting; `admin` and `agent` roles can write tickets, while `viewer` is read-only for tickets.
- Limitations: role assignment and invitations do not yet have management endpoints. Classification, sentiment, summarization, and automated workflows are not yet implemented. This role check currently applies to ticket writes only.
- Next: ticket analysis and controlled workflows.
