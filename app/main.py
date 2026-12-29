"""Application entry point."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app import health as checks
from app.api import analysis, answers, auth, documents, members, tickets, workflows

app = FastAPI(title="SupportFlow AI", version="0.1.0")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(tickets.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(answers.router, prefix="/api/v1")
app.include_router(analysis.router, prefix="/api/v1")
app.include_router(members.router, prefix="/api/v1")
app.include_router(workflows.router, prefix="/api/v1")
app.include_router(workflows.queue_router, prefix="/api/v1")


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/ready",
    tags=["operations"],
    responses={503: {"description": "A dependency or migration is not ready"}},
)
def readiness() -> JSONResponse:
    database, migrations = checks.database_state()
    redis = checks.redis_ready()
    ready = database and migrations and redis
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "checks": {
                "database": "ok" if database else "unavailable",
                "migrations": "ok" if migrations else "not_ready",
                "redis": "ok" if redis else "unavailable",
            },
        },
        headers={"Cache-Control": "no-store"},
    )
