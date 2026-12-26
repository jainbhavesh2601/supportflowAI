import pytest

from app.ai import embed_texts, generate_answer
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


def test_answer_rejects_unknown_citation(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("ANSWER_MODEL", "test-model")
    get_settings.cache_clear()

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": '{"answer":"hello","citations":["unknown"]}'}}]
            }

    monkeypatch.setattr("app.ai.httpx.post", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="Invalid source citation"):
        generate_answer("question", [{"id": "allowed", "content": "source"}])
    get_settings.cache_clear()


def test_answer_accepts_validated_json(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("ANSWER_MODEL", "test-model")
    get_settings.cache_clear()

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": '{"answer":"Draft","citations":["source-1"]}'}}]
            }

    monkeypatch.setattr("app.ai.httpx.post", lambda *args, **kwargs: Response())
    answer = generate_answer("question", [{"id": "source-1", "content": "source"}])
    assert answer.answer == "Draft"
    assert answer.citations == ["source-1"]
    get_settings.cache_clear()
