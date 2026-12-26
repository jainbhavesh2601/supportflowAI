# SupportFlow AI

SupportFlow AI is a multi-tenant support platform under construction. See [plan.md](plan.md) for milestones and [AGENT.md](AGENT.md) for working conventions. Currently only the application skeleton and liveness endpoint are implemented; authentication, tickets, ingestion, AI workflows, migrations, and deployment are not yet implemented.

## Local development

Use Python 3.11–3.13. Create a virtual environment, install `pip install -e '.[dev]'`, and run `uvicorn app.main:app --reload`. Visit `/health` or `/docs`. Run `ruff check .`, `ruff format --check .`, `pytest`, and `pip-audit` for checks.

For the container skeleton, copy `.env.example` to `.env` and set a strong `POSTGRES_PASSWORD`; ensure the password in `DATABASE_URL` matches and is URL-encoded if necessary. Run `docker compose up --build`. The database and Redis containers are provisioned but not yet connected to the API. Do not use example values in production.

## Deployment status

Production deployment instructions will be completed with the operational hardening milestone. This skeleton is not production-ready.
