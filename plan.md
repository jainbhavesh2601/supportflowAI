# SupportFlow AI implementation plan

Work in a phase or feature branch, document each phase under `docs/phases/`, and make coherent commits. Report changed files, concepts learned, commands, tests, limitations, and the next milestone. Ask before destructive actions, paid services, credentials, or major stack changes.

1. Foundation: repository, conventions, configuration, containers, CI, changelog, and docs.
2. Vertical slice: organization authentication, tenant-scoped tickets, background document ingestion, embeddings, vector retrieval, and cited answers.
3. Ticket management and access: roles, ticket operations, classification, sentiment, summaries, and pagination.
4. Controlled workflows: structured validation, audit history, escalation, and human approval.
5. Operational hardening: retries, rate limits, caching, health, security, and deployment.
6. Demonstration and release: interface, documentation, and full acceptance checks.

Acceptance requires clean migrations, verified tenant isolation, tests, container startup, and either deployment or complete deployment instructions. Hosted AI calls require explicit approval and credentials before use.

Current status: the vertical slice, controlled workflow, and operational hardening passed synthetic tests with isolated PostgreSQL, Redis, worker, and local Ollama. Readiness, versioned API rate limits, tenant-scoped job monitoring, fenced administrator recovery, opt-in bounded automatic recovery, opt-in ticket analysis on creation, account-wide logout revocation, transactional audit history for key actions, hash-locked Python dependencies, pinned container images, a synthetic backup/restore drill, and deployment guidance are implemented. A same-origin demonstration workspace is available at `/`, including a tenant-scoped document library; a real browser-to-worker test passed ingestion, cited Ollama drafting, source display, and human approval using disposable services. Operational hardening remains in progress: customer delivery, complete audit coverage and retention, container vulnerability scanning, production backup configuration, and production deployment remain. Hosted CI passed for the previously published revision; new commits still require hosted verification. The user's persistent database has not been migrated by these tests.
