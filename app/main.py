"""Application entry point."""

from fastapi import FastAPI

from app.api import auth, documents, tickets

app = FastAPI(title="SupportFlow AI", version="0.1.0")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(tickets.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok"}
