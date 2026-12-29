"""Application entry point."""

from fastapi import FastAPI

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
