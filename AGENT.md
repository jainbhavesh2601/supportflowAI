Project: SupportFlow AI
Purpose: A multi-tenant platform for managing support tickets and generating grounded assistance.
Stack: Python, FastAPI, PostgreSQL with pgvector, SQLAlchemy, Alembic, Redis, Celery, Docker, and pytest.

## Available skills and tools

The session provides document, PDF, spreadsheet, presentation, browser, and other specialized skills. Use a skill only when relevant and available in the current session. Python, Git, Docker, and uv are installed; sandbox restrictions may require approved execution outside the sandbox. Never assume an unlisted tool is available.

Locally installed skills include `caveman` (concise communication), `ponytail` (small, complete coding changes), `unslop` (UI design refinement), and `context7-mcp` (library documentation). Skill availability depends on the session. Context7 documentation lookups also require its MCP tools to be connected; installation of its skill alone does not provide them.

## Architecture

A modular FastAPI application serves versioned endpoints. PostgreSQL stores organization-scoped data and vector embeddings; Redis and Celery handle background work. Hosted AI providers are configurable and require credentials supplied through environment variables. Document chunks provide traceable citations. Workers and API endpoints must enforce tenant isolation.

## Conventions

Use small modules, type annotations, Pydantic validation, SQLAlchemy transactions, and Alembic migrations. Never commit secrets, private data, or .env files. Validate AI output, enforce authorization for tenant data, and surface failures. Update tests and documentation with behavior changes.

## Commands

Create an environment with `python -m venv .venv`. Install `requirements-build.lock` and `requirements-dev.lock` with `pip install --require-hashes -r <file>`, then install the project with `pip install --no-build-isolation --no-deps -e .`. Run checks with `ruff check .`, `ruff format --check .`, `pytest`, and `pip-audit`. Run the API with `uvicorn app.main:app --reload` after `alembic upgrade head`. For Compose, start PostgreSQL and Redis, run `docker compose run --rm --build api alembic upgrade head`, then start the API and worker with `docker compose up -d --build`. Configure `.env` first.

## Deployment

Use the deployment instructions in README.md. Supply secrets through a deployment secret manager, configure TLS and persistent PostgreSQL storage, run migrations as a release step, and run API and worker processes separately. Never use development credentials in production.
