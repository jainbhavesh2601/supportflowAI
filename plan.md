# SupportFlow AI implementation plan

Work in a phase or feature branch, document each phase under `docs/phases/`, and make coherent commits. Report changed files, concepts learned, commands, tests, limitations, and the next milestone. Ask before destructive actions, paid services, credentials, or major stack changes.

1. Foundation: repository, conventions, configuration, containers, CI, changelog, and docs.
2. Vertical slice: organization authentication, tenant-scoped tickets, background document ingestion, embeddings, vector retrieval, and cited answers.
3. Ticket management and access: roles, ticket operations, classification, sentiment, summaries, and pagination.
4. Controlled workflows: structured validation, audit history, escalation, and human approval.
5. Operational hardening: retries, rate limits, caching, health, security, and deployment.
6. Demonstration and release: interface, documentation, and full acceptance checks.

Acceptance requires clean migrations, verified tenant isolation, tests, container startup, and either deployment or complete deployment instructions. Hosted AI calls require explicit approval and credentials before use.

Current status: the first vertical slice passed a synthetic end-to-end Compose test with an isolated PostgreSQL database, Redis, worker, and local Ollama. Phase 2 has ticket management, on-request analysis, invitations, and agent/viewer role management; automatic analysis and controlled workflows remain. The user's persistent database has not been migrated by this test.
