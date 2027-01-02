# SupportFlow AI

SupportFlow AI is a multi-tenant support platform under construction. See [plan.md](plan.md) for milestones and [AGENT.md](AGENT.md) for working conventions. The vertical slice has been exercised with isolated PostgreSQL, Redis, Celery, and local Ollama models. Your configured services and production deployment may differ and have not been verified.

## Architecture

```mermaid
flowchart LR
    Browser[Browser workspace] --> API[FastAPI versioned API]
    API --> DB[(PostgreSQL + pgvector)]
    API --> Redis[(Redis queue and limits)]
    Redis --> Worker[Celery worker]
    Worker --> DB
    Worker --> AI[Configured AI provider]
    Scheduler[Optional recovery scheduler] --> Redis
    Redis --> Recovery[Dedicated recovery worker]
    Recovery --> DB
    Recovery --> Redis
```

The API authenticates users and applies organization and role checks. Documents are extracted and chunked by workers; embeddings and metadata are stored in PostgreSQL. A controlled workflow classifies a ticket, retrieves organization-scoped chunks, and produces a schema-validated draft with citations for human review. Redis backs the queue and rate limits. The optional recovery worker requeues stale work with attempt fencing.

## Local development

Use Python 3.11–3.13. Create a virtual environment, install the verified build and development dependencies with `pip install --require-hashes -r requirements-build.lock` and `pip install --require-hashes -r requirements-dev.lock`, then install the project with `pip install --no-build-isolation --no-deps -e .`. Set `DATABASE_URL` and a random `JWT_SECRET` of at least 32 characters in your environment, run `alembic upgrade head`, then `uvicorn app.main:app --reload`. Visit `/health` for process liveness, `/ready` for database, migration, and Redis readiness, or `/docs` for the API. Readiness returns 503 when a required dependency is unavailable or the database migration revision is not current; it does not check worker or AI-provider health. Run `ruff check .`, `ruff format --check .`, `pytest`, and `pip-audit` for checks. The included `.env.example` uses Compose service names and needs adjustment for an API running directly on the host.

`requirements.lock`, `requirements-dev.lock`, and `requirements-build.lock` pin resolved versions and distribution hashes. Docker uses the runtime and build locks; CI uses the development and build locks. To update them deliberately with `uv`, run:

```bash
uv pip compile --universal --generate-hashes --output-file requirements-build.lock requirements-build.in
uv pip compile --universal --generate-hashes --output-file requirements.lock pyproject.toml
uv pip compile --universal --generate-hashes --constraint requirements.lock --extra dev --output-file requirements-dev.lock pyproject.toml
```

Review and test lock updates together. The Python base image and the supplied PostgreSQL and Redis images are pinned to multi-platform digests. Dependabot is configured to check Dockerfile and GitHub Actions updates when enabled in the hosted repository; update Compose image digests deliberately as well. Pinning does not prove images are vulnerability-free or make every build artifact byte-for-byte reproducible.

### Demonstration workspace

Once the API and worker are running, open `http://127.0.0.1:8000/` (adjust the port if configured). Register an organization or sign in, create a ticket, and upload a `.txt` or `.pdf` document. Select a ticket and use **Analyze ticket** to request classification, priority, sentiment, and a summary; **Refresh analyses** shows the latest 20 results. Use **Check ingestion status** until documentation is ready, then choose **Generate draft** and **Refresh drafts** until the workflow is ready for review. Check the cited document and page before approving or rejecting. Approval records an internal decision; it does not send a customer message. Escalated drafts require an administrator. Viewers can read but cannot create or review.

The demonstration uses the same API and tenant permissions as Swagger. The token is kept only in the current page's memory: refreshing the page or closing it signs you out locally, but does not revoke the token. The **Sign out** button calls `POST /api/v1/auth/logout` to revoke all of that user's tokens; if that request fails, the browser clears its token and reports that server-side revocation failed. Signing out on one device signs out the same account on all devices. The document library lists the organization's uploads with pagination and status filtering, including after signing in again. Draft and ingestion status refreshes are manual, and the interface covers a subset of the API. AI generation requires a configured, running worker and provider, such as local Ollama; provider charges remain subject to approval. A browser journey using disposable PostgreSQL and Redis, a real worker, and local Ollama passed; see the [acceptance report](docs/phases/phase-5-browser-acceptance/README.md).

Register an organization and its initial administrator at `POST /api/v1/auth/register` with `organization`, `email`, and `password` (at least 12 characters). Log in at `POST /api/v1/auth/login` with email and password, then send the returned bearer token to create a ticket at `POST /api/v1/tickets` and read it at `GET /api/v1/tickets/{id}`. List tickets at `GET /api/v1/tickets` using optional `status`, `sort_by` (`created_at` or `title`), `direction`, `limit`, and `offset` parameters. Update title, description, or status with `PATCH /api/v1/tickets/{id}`. Admins and agents can write tickets, upload documents, and request AI work; viewers can read their organization's tickets, documents, and analysis records. Emails are currently unique across organizations.

An administrator can create a 24-hour, single-use invitation with `POST /api/v1/organization/invitations` using `email` and role `agent` or `viewer`. The response contains a secret token once; share it securely with the intended recipient. No email is sent. The recipient submits the token and a new password to `POST /api/v1/invitations/accept`. Administrators can list members with `GET /api/v1/organization/members` and change an agent or viewer role with `PATCH /api/v1/organization/members/{id}`. The initial administrator cannot be changed or transferred yet. Invitation creation and acceptance are rate-limited; invitation revocation is not implemented.

The API is not production-ready: administrator transfer, finer-grained session controls, and the remaining planned features are outstanding. Session revocation is per account, not per device. Requests already in progress when a token is revoked may still complete.

Redis-backed limits protect all `/api/v1` routes. Defaults per client address are 10 logins, 5 registration/invitation requests, 10 uploads, and 20 combined AI/recovery requests per 60 seconds. Other versioned API requests share a separate 300-request limit; the specialized limits do not also consume that general quota. Exceeding a limit returns HTTP 429 with `Retry-After`. Versioned API requests return 503 if Redis is unavailable; `/health` and `/ready` remain accessible. Configure `RATE_LIMIT_WINDOW_SECONDS`, `RATE_LIMIT_LOGIN`, `RATE_LIMIT_REGISTRATION`, `RATE_LIMIT_UPLOAD`, `RATE_LIMIT_AI`, and `RATE_LIMIT_DEFAULT` as needed. `RATE_LIMIT_ENABLED=false` is for isolated development or tests, not production.

`RATE_LIMIT_KEY_PREFIX` separates counters belonging to different deployments sharing Redis. Use the same prefix across all API instances of one deployment, and different prefixes for separate deployments.

The limiter uses the client address supplied by the ASGI server and does not directly trust `X-Forwarded-For`. Behind a reverse proxy, configure the server to trust forwarded addresses only from your own proxies and ensure the proxy removes untrusted forwarded headers; otherwise limits can be bypassed or all clients can share one limit. Per-address limits can also affect users behind shared networks.

To request a background ticket analysis, call `POST /api/v1/tickets/{id}/analyses`, then poll `GET /api/v1/tickets/{id}/analyses/{analysis_id}`. The result contains a category (`billing`, `technical`, `account`, or `other`), priority (`low`, `medium`, `high`, or `urgent`), sentiment (`negative`, `neutral`, or `positive`), and summary. `GET /api/v1/tickets/{id}/analyses` lists prior analyses. Each record stores the model and ticket snapshot used. These advisory results can be requested manually or generated automatically when configured; they do not change the ticket or send a response. Review them before relying on them.

Automatic analysis on ticket creation is **disabled by default**. After approving the configured provider's data handling and any paid calls, set `AUTO_ANALYZE_NEW_TICKETS=true` to queue analysis for each new ticket. The create response includes `automatic_analysis_id` and `automatic_analysis_queue_status` (`enqueued`, `failed`, or `uncertain`); poll the analysis endpoint for its actual status. A ticket and its analysis record are committed together. If queueing fails, the ticket still exists and the response reports the failure; check its analysis history before retrying. If the API process stops between database commit and queue publication, an analysis can remain queued without a message; optional stale-job recovery can address it. A configured AI base URL, API key, and answer model are required when this option is enabled.

### Controlled workflows and review

An admin or agent can start a reviewable workflow with `POST /api/v1/tickets/{ticket_id}/workflows`. It classifies a snapshot of the ticket, retrieves tenant-scoped documentation, and drafts a cited answer in the background. Poll `GET /api/v1/tickets/{ticket_id}/workflows/{workflow_id}`; `GET /api/v1/tickets/{ticket_id}/workflows` lists the ticket's runs. Statuses are `queued`, `processing`, `awaiting_review`, `approved`, `rejected`, and `failed`.

All drafts require human review. High or urgent priority, negative sentiment, and missing documentation escalate a workflow; an administrator must review escalated cases. Administrators can find pending escalations across their organization at `GET /api/v1/workflows/escalations`. Set `ESCALATE_HIGH_PRIORITY=false` or `ESCALATE_NEGATIVE_SENTIMENT=false` to change those rules for newly created workflows. Missing documentation always escalates. Reviewers should check the saved ticket snapshot and source excerpts: model classification and citations do not guarantee accuracy, and edited text is not automatically revalidated against citations.

Review with `POST /api/v1/tickets/{ticket_id}/workflows/{workflow_id}/review`, for example `{"decision":"approve","edited_answer":"Your reviewed response"}` or `{"decision":"reject","reason":"Needs more information"}`. `edited_answer` is optional for approval when a generated draft exists; an administrator must supply one when no documentation was found. A rejection requires a reason. A decision is final, and concurrent review attempts cannot both succeed. View the tenant-scoped audit trail at `GET /api/v1/tickets/{ticket_id}/workflows/{workflow_id}/events`.

Approval records an internal decision only; no customer delivery integration exists. The older `/draft-answer` endpoint is a preview and likewise sends nothing. Workflow events record workflow actions; job recovery history records manual and automatic recovery.

Administrators can list their organization's application events at `GET /api/v1/audit-events` with `limit` and `offset`. These records cover successful organization registration, login, logout, ticket creation and updates, document uploads, invitation creation and acceptance, and member role changes. The action and resource identifiers are recorded without passwords, tokens, ticket text, or document contents, in the same transaction as the action. Failed authentication and many other actions are not recorded. The database history is not tamper-evident and has no retention controls yet; it is not a complete compliance audit trail.

Upload a UTF-8 `.txt` or `.pdf` (up to 5 MiB) as multipart field `file` to `POST /api/v1/documents`. Poll `GET /api/v1/documents/{id}` for `queued`, `processing`, `ready`, or `failed`. Run a Redis server and a separate worker with `celery -A app.worker:celery_app worker --loglevel=info` (on Windows, use a supported Celery worker environment such as Linux). Configure `REDIS_URL`, `AI_BASE_URL`, `AI_API_KEY`, `EMBEDDING_MODEL`, and `EMBEDDING_DIMENSIONS` in the environment. The provider must offer an OpenAI-compatible embeddings endpoint and return the configured 768- or 1,536-dimensional vectors. Hosted provider use may incur charges and requires approval before calling. Extraction and provider errors are recorded as failed jobs; transient provider failures are retried up to three times.

List organization documents at `GET /api/v1/documents` with optional `status`, `limit`, and `offset`; newest documents appear first. The response contains metadata and ingestion status, not file contents. Administrators, agents, and viewers can read their organization's documents.

### Recovering background jobs

Administrators can inspect their organization's jobs at `GET /api/v1/jobs/{kind}`, where `kind` is `documents`, `analyses`, or `workflows`. Use `status`, `stale_only`, `limit`, and `offset` to filter and paginate. The response contains status and timing metadata, associated ticket IDs for analyses and workflows, a `stale` flag, and a `recovery_eligible` flag for the manual retry endpoint; it does not include ticket or document content. Eligibility is a snapshot and may change before a retry. A legacy processing job with no start time cannot be identified as stale by this view. These endpoints are available in `/docs` and are limited to administrators.

For an existing failed document, analysis, or workflow, an administrator can call `POST /api/v1/jobs/{kind}/{job_id}/retry` with `kind` set to `documents`, `analyses`, or `workflows`. Queued or processing jobs are also eligible after `JOB_RECOVERY_STALE_SECONDS` (default 3600; minimum 60). The job response includes `queued_at` and `processing_started_at`; fresh jobs and completed jobs return 409. Legacy processing jobs without an attempt identifier cannot be recovered through this endpoint.

Each attempt is fenced: after recovery, an older worker cannot save its result over a newer attempt. Recovery actions are recorded at `GET /api/v1/jobs/{kind}/{job_id}/recoveries`; workflow recovery also adds workflow events. A 503 on initial queueing includes the job ID. A 503 during recovery includes a recovery ID; check job status and history before retrying because delivery may be uncertain. Recovery can repeat model calls and may incur provider charges. Choose a stale threshold longer than legitimate job durations.

Automatic recovery is **disabled by default**. Before enabling it, approve any repeated hosted-provider calls and their potential cost. To opt in for the Compose stack, set `AUTO_RECOVERY_ENABLED=true` in the deployment environment, then start the normal services plus the recovery profile with `docker compose --profile recovery up -d --build`. A scheduler scans every minute through a dedicated recovery worker, independently of AI workers. Stale queued jobs and stale processing jobs with attempt identifiers are eligible; failed jobs and legacy processing jobs require an administrator. `AUTO_RECOVERY_MAX_ATTEMPTS` defaults to three per job over its lifetime, including queue-publication failures. Exhausted jobs remain stale, produce warning logs, and require operator attention. Automatic history entries have `trigger: "automatic"` and no requesting user; manual entries have `trigger: "manual"`. Monitor both recovery processes, failed or stale jobs, and the queue: an unavailable scheduler or recovery worker cannot recover jobs.

After ingestion, `POST /api/v1/tickets/{id}/draft-answer` retrieves tenant-scoped chunks using PostgreSQL vector search and requests a draft with source citations. Set `ANSWER_MODEL` to a model supported by the configured provider's OpenAI-compatible chat completions endpoint. The output schema and citation IDs are validated, but this cannot guarantee factual accuracy or prevent every prompt injection; a human must review drafts. The endpoint does not send messages and currently performs AI calls synchronously.

### Ollama for local development

Ollama provides OpenAI-compatible endpoints. For an API and worker running on the same Windows host as Ollama, configure `.env` with:

```dotenv
AI_BASE_URL=http://127.0.0.1:11434/v1
AI_API_KEY=ollama
EMBEDDING_MODEL=nomic-embed-text
EMBEDDING_DIMENSIONS=768
ANSWER_MODEL=llama3.2
```

`ollama` is an ignored placeholder required by the current client, not an OpenAI credential. Pull the two models with `ollama pull nomic-embed-text` and `ollama pull llama3.2`, or choose an installed local answer model that supports JSON responses. Downloads require several gigabytes. Local inference with these models has passed an isolated end-to-end test. Cloud models can have different privacy and billing implications; these examples are for local inference. In a container, `127.0.0.1` refers to the container and must be replaced with a reachable Ollama host address.

Use the same embedding model and dimensions for ingestion and retrieval. Changing models requires a separate clean index or a deliberate re-embedding process; do not mix existing vectors across models. The migration preserves legacy vectors but excludes them from retrieval because their embedding model was not recorded. No automatic re-ingestion is performed.

For Docker Compose, copy `.env.example` to `.env` and set a strong `POSTGRES_PASSWORD` and `JWT_SECRET`; ensure the password in `DATABASE_URL` matches and is URL-encoded if necessary. Set `DOCKER_AI_BASE_URL=http://host.docker.internal:11434/v1` when Ollama runs on the Windows host; `AI_BASE_URL` remains the host-side address. Run migrations before starting the worker:

```powershell
docker compose up -d db redis
docker compose run --rm --build api alembic upgrade head
docker compose up -d --build
```

Compose starts PostgreSQL, Redis, the API, and a worker. The API binds to localhost by default; use `API_PORT` to change the host port. Its container health check uses `/ready`. The full flow passed an isolated Compose test with a temporary database and local Ollama; the application's persistent database still needs the migration command above. Do not use example credentials in production.

When upgrading an existing installation to the job-fencing migration, let active jobs finish and stop old worker processes before applying migrations. Older worker versions do not enforce attempt fencing. Restart workers using the new image after the migration; legacy in-flight jobs without attempt metadata require operator investigation.

## Integration tests

The default `pytest` run skips tests requiring external services. CI separately starts disposable PostgreSQL with pgvector and Redis, then exercises migrations, readiness, shared rate limits, background ingestion, vector retrieval, tenant isolation, and recovery races. Test embeddings are substituted only in the test process; no AI provider is called. CI's password-free PostgreSQL configuration is restricted to its disposable service and must never be used for a deployment.

To run these tests locally, provide `SUPPORTFLOW_TEST_DATABASE_URL` for a **disposable local PostgreSQL database named `supportflow_test`** and `SUPPORTFLOW_TEST_REDIS_URL` for local Redis database 15, then run `pytest tests/integration -q`. The tests apply migrations and create synthetic rows and queue entries; never point them at a database or Redis instance containing important data. Without both variables the integration tests are skipped.

For a separate disposable backup/restore drill, set `SUPPORTFLOW_BACKUP_TEST=1` and run `python tests/integration/check_backup_restore.py` with Docker available. It creates a temporary PostgreSQL container, migrates and backs up synthetic data, restores into a second database in that container, verifies ticket, document, and vector data, and removes the container. It does not back up your configured database.

To exercise automatic recovery after a real worker crash in an isolated test stack, set `SUPPORTFLOW_CRASH_DRILL=1` and run `python tests/integration/run_crash_drill.py`. The test uses a simulated embedding service, kills only its own disposable worker, advances a synthetic job's age, verifies recovery and audit history, and removes its test stack. It does not test your configured deployment.

## Deployment status

See [deployment and operations](docs/deployment.md) for configuration, release checks, and recovery guidance. The application is not yet production-ready; the guide identifies the remaining blockers.

## Interview explanation

SupportFlow AI is a modular support API with a background AI workflow. I chose PostgreSQL with pgvector to keep tenant records and searchable documentation together, Redis and Celery to move ingestion and analysis out of request handling, and schema validation plus human review to constrain model output. Organization filters and role checks are enforced in the application and tested across tenants; this is not a substitute for database row-level security. Attempt fencing and optional bounded recovery protect stored results from stale workers, although retries can duplicate provider calls. The remaining work includes customer delivery, more complete audit and security controls, and validation of an actual deployment.
