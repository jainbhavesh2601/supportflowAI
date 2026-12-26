import pytest

from app.ai import embed_texts
from app.config import get_settings


def test_embedding_output_validation(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-model")
    get_settings.cache_clear()

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"index": 0, "embedding": [1.0]}]}

    monkeypatch.setattr("app.ai.httpx.post", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="Invalid embedding response"):
        embed_texts(["sample"])
    get_settings.cache_clear()
