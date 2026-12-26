# SupportFlow AI

SupportFlow AI is a multi-tenant support platform under construction. See [plan.md](plan.md) for milestones and [AGENT.md](AGENT.md) for working conventions. Registration, JWT login, and tenant-scoped ticket creation and retrieval are implemented and tested with SQLite. PostgreSQL integration, ingestion, AI workflows, and production deployment are not yet verified.

## Local development

Use Python 3.11–3.13. Create a virtual environment and install `pip install -e '.[dev]'`. Set `DATABASE_URL` and a random `JWT_SECRET` of at least 32 characters in your environment, run `alembic upgrade head`, then `uvicorn app.main:app --reload`. Visit `/health` or `/docs`. Run `ruff check .`, `ruff format --check .`, `pytest`, and `pip-audit` for checks. The included `.env.example` uses Compose service names and needs adjustment for an API running directly on the host.

Register an organization and its initial administrator at `POST /api/v1/auth/register` with `organization`, `email`, and `password` (at least 12 characters). Log in at `POST /api/v1/auth/login` with email and password, then send the returned bearer token to create a ticket at `POST /api/v1/tickets` and read it at `GET /api/v1/tickets/{id}`. Emails are currently unique across organizations. Registration creates a new organization; invitations and role management are not implemented.

The API is not production-ready: login rate limiting, token revocation, organization membership management, PostgreSQL verification, and the remaining planned features are outstanding.

For the container skeleton, copy `.env.example` to `.env` and set a strong `POSTGRES_PASSWORD` and `JWT_SECRET`; ensure the password in `DATABASE_URL` matches and is URL-encoded if necessary. Run `docker compose up --build`, then apply migrations as a separate release step. Container startup has not been verified. Do not use example values in production.

## Deployment status

Production deployment instructions will be completed with the operational hardening milestone. This skeleton is not production-ready.
