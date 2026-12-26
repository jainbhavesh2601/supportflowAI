"""Hosted embedding client. Credentials and provider URL must be configured."""

import math

import httpx

from app.config import get_settings


def embed_texts(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    if not settings.ai_base_url or not settings.ai_api_key or not settings.embedding_model:
        raise RuntimeError("Embedding provider is not configured")
    response = httpx.post(
        f"{settings.ai_base_url.rstrip('/')}/embeddings",
        headers={"Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}"},
        json={"model": settings.embedding_model, "input": texts},
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    entries = payload.get("data", []) if isinstance(payload, dict) else []
    if not isinstance(entries, list) or len(entries) != len(texts):
        raise ValueError("Invalid embedding response")
    try:
        indexed = {item["index"]: item["embedding"] for item in entries}
        vectors = [indexed[i] for i in range(len(texts))]
        if any(
            not isinstance(vector, list)
            or len(vector) != 1536
            or any(
                isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
                for x in vector
            )
            for vector in vectors
        ):
            raise ValueError("Invalid embedding response")
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("Invalid embedding response") from exc
    return vectors
