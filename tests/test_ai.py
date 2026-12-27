import pytest

from app.ai import analyze_ticket, embed_texts, generate_answer
from app.config import get_settings


@pytest.fixture(autouse=True)
def isolate_embedding_configuration(monkeypatch):
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "1536")
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_embedding_request_dimensions(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "ignored-by-local-ollama")
    monkeypatch.setenv("AI_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-model")
    monkeypatch.setenv("EMBEDDING_REQUEST_DIMENSIONS", "1536")
    get_settings.cache_clear()
    requests = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"index": 0, "embedding": [0.1] * 1536}]}

    def post(*args, **kwargs):
        requests.append(kwargs["json"])
        return Response()

    monkeypatch.setattr("app.ai.httpx.post", post)
    assert len(embed_texts(["sample"])[0]) == 1536
    assert requests[0]["dimensions"] == 1536
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS")
    get_settings.cache_clear()
    embed_texts(["sample"])
    assert "dimensions" not in requests[1]
    get_settings.cache_clear()


def test_nomic_embedding_uses_768_dimensions(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "ollama")
    monkeypatch.setenv("AI_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "768")
    monkeypatch.delenv("EMBEDDING_REQUEST_DIMENSIONS", raising=False)
    get_settings.cache_clear()

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"index": 0, "embedding": [0.1] * 768}]}

    monkeypatch.setattr("app.ai.httpx.post", lambda *args, **kwargs: Response())
    assert len(embed_texts(["sample"])[0]) == 768
    get_settings.cache_clear()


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


def test_ticket_analysis_rejects_invalid_output(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-32-characters")
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid/v1")
    get_settings.cache_clear()

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            content = (
                '{"category":"made-up","priority":"high","sentiment":"neutral","summary":"Test"}'
            )
            return {"choices": [{"message": {"content": content}}]}

    monkeypatch.setattr("app.ai.httpx.post", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="Invalid ticket analysis response"):
        analyze_ticket("title", "description", "test-model")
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
