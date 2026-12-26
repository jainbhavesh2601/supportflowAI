# SupportFlow AI

SupportFlow AI is a multi-tenant support platform under construction. See [plan.md](plan.md) for milestones and [AGENT.md](AGENT.md) for working conventions. Registration, JWT login, tenant-scoped tickets, and document ingestion have local tests with SQLite and test substitutes. PostgreSQL, Redis, live AI providers, and production deployment are not yet verified.

## Local development

Use Python 3.11–3.13. Create a virtual environment and install `pip install -e '.[dev]'`. Set `DATABASE_URL` and a random `JWT_SECRET` of at least 32 characters in your environment, run `alembic upgrade head`, then `uvicorn app.main:app --reload`. Visit `/health` or `/docs`. Run `ruff check .`, `ruff format --check .`, `pytest`, and `pip-audit` for checks. The included `.env.example` uses Compose service names and needs adjustment for an API running directly on the host.

Register an organization and its initial administrator at `POST /api/v1/auth/register` with `organization`, `email`, and `password` (at least 12 characters). Log in at `POST /api/v1/auth/login` with email and password, then send the returned bearer token to create a ticket at `POST /api/v1/tickets` and read it at `GET /api/v1/tickets/{id}`. Emails are currently unique across organizations. Registration creates a new organization; invitations and role management are not implemented.

The API is not production-ready: login rate limiting, token revocation, organization membership management, PostgreSQL verification, and the remaining planned features are outstanding.

Upload a UTF-8 `.txt` or `.pdf` (up to 5 MiB) as multipart field `file` to `POST /api/v1/documents`. Poll `GET /api/v1/documents/{id}` for `queued`, `processing`, `ready`, or `failed`. Run a Redis server and a separate worker with `celery -A app.worker:celery_app worker --loglevel=info` (on Windows, use a supported Celery worker environment such as Linux). Configure `REDIS_URL`, `AI_BASE_URL`, `AI_API_KEY`, and `EMBEDDING_MODEL` in the environment. The provider must offer an OpenAI-compatible embeddings endpoint and return 1,536-dimensional vectors. Provider use may incur charges and requires approval before calling. Extraction and provider errors are recorded as failed jobs; transient provider failures are retried up to three times. A crashed worker can leave a job in `processing`; recovery is not yet implemented.

After ingestion, `POST /api/v1/tickets/{id}/draft-answer` retrieves tenant-scoped chunks using PostgreSQL vector search and requests a draft with source citations. Set `ANSWER_MODEL` to a model supported by the configured provider's OpenAI-compatible chat completions endpoint. The output schema and citation IDs are validated, but this cannot guarantee factual accuracy or prevent every prompt injection; a human must review drafts. The endpoint does not send messages and currently performs AI calls synchronously. PostgreSQL vector retrieval and live provider calls have not been verified.

For the container skeleton, copy `.env.example` to `.env` and set a strong `POSTGRES_PASSWORD` and `JWT_SECRET`; ensure the password in `DATABASE_URL` matches and is URL-encoded if necessary. Run `docker compose up --build`, then apply migrations as a separate release step. Container startup has not been verified. Do not use example values in production.

## Deployment status

Production deployment instructions will be completed with the operational hardening milestone. This skeleton is not production-ready.
