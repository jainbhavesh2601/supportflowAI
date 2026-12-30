# General API rate limits

- Added a configurable fallback limit for all versioned API routes without a specialized quota. Sensitive login, registration, upload, AI, and job-recovery limits remain separate. `/health` and `/ready` remain exempt.
- Files changed: configuration, rate-limit middleware, `.env.example`, unit and PostgreSQL/Redis integration tests, README, deployment guide, changelog, and plan.
- Commands: `ruff check .`, `ruff format --check .`, `pytest -q`, `pytest tests/integration -q` against disposable PostgreSQL/Redis, and JavaScript syntax checks.
- Results: 62 tests passed and five service tests were skipped in the default run; all five integration tests passed separately. The real Redis test verified a general quota shared across API client sessions, an independent login quota, and exempt health checks. One third-party TestClient warning remains.
- Concepts: a fallback policy covers new routes by default; Redis shares counters between API instances. Limiting by client address requires correct reverse-proxy trust settings.
- Limitations: quotas apply per IP address, so shared networks can share a quota. This is not per-user or per-organization abuse prevention. Redis failure now makes all versioned API routes, including logout, return 503; health and readiness remain available. Hosted CI and production load testing have not been run.
- Next: broader audit coverage, delivery integration, and environment-specific deployment safeguards.
