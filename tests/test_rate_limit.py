from redis.exceptions import ConnectionError as RedisConnectionError

from app.config import get_settings
from app.rate_limit import policy_for


class FakeRedis:
    def __init__(self, fail=False):
        self.counts = {}
        self.fail = fail

    async def eval(self, _script, _numkeys, key, window_ms):
        if self.fail:
            raise RedisConnectionError("test failure")
        self.counts[key] = self.counts.get(key, 0) + 1
        return [self.counts[key], window_ms]

    async def aclose(self):
        pass


def enable_limiter(monkeypatch, fake):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "2")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setattr("app.rate_limit.create_client", lambda _: fake)
    get_settings.cache_clear()


def test_sensitive_routes_are_classified():
    assert policy_for("POST", "/api/v1/auth/login") == "login"
    assert policy_for("POST", "/api/v1/auth/register") == "registration"
    assert policy_for("POST", "/api/v1/invitations/accept") == "registration"
    assert policy_for("POST", "/api/v1/organization/invitations") == "registration"
    assert policy_for("POST", "/api/v1/documents") == "upload"
    for action in ("draft-answer", "analyses", "workflows"):
        assert policy_for("POST", f"/api/v1/tickets/ticket-1/{action}") == "ai"
    assert policy_for("POST", "/api/v1/jobs/workflows/job-1/retry") == "ai"
    assert policy_for("GET", "/ready") is None
    assert policy_for("POST", "/api/v1/tickets/ticket-1/workflows/wf/review") == "default"
    assert policy_for("GET", "/api/v1/documents") == "default"
    assert policy_for("GET", "/api/v10/documents") is None


def test_general_api_limit_and_independent_sensitive_limits(client, monkeypatch):
    api, _ = client
    fake = FakeRedis()
    enable_limiter(monkeypatch, fake)
    monkeypatch.setenv("RATE_LIMIT_DEFAULT", "2")
    get_settings.cache_clear()
    assert api.get("/api/v1/tickets").status_code == 401
    assert api.get("/api/v1/documents").status_code == 401
    assert api.get("/api/v1/tickets").status_code == 429
    assert (
        api.post(
            "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong"}
        ).status_code
        == 401
    )
    assert api.get("/health").status_code == 200


def test_general_api_fails_closed_if_redis_unavailable(client, monkeypatch):
    api, _ = client
    enable_limiter(monkeypatch, FakeRedis(fail=True))
    assert api.get("/api/v1/tickets").status_code == 503
    assert api.post("/api/v1/auth/logout").status_code == 503
    assert api.get("/health").status_code == 200


def test_login_limit_ignores_spoofed_forwarded_headers(client, monkeypatch):
    api, _ = client
    fake = FakeRedis()
    enable_limiter(monkeypatch, fake)
    payload = {"email": "nobody@example.com", "password": "wrong-password"}
    assert (
        api.post(
            "/api/v1/auth/login", json=payload, headers={"X-Forwarded-For": "1.2.3.4"}
        ).status_code
        == 401
    )
    assert (
        api.post(
            "/api/v1/auth/login", json=payload, headers={"X-Forwarded-For": "5.6.7.8"}
        ).status_code
        == 401
    )
    limited = api.post("/api/v1/auth/login", json=payload)
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"
    assert limited.headers["cache-control"] == "no-store"
    assert len(fake.counts) == 1
    assert "nobody@example.com" not in next(iter(fake.counts))
    assert api.get("/health").status_code == 200


def test_limiter_fails_closed_without_blocking_liveness(client, monkeypatch):
    api, _ = client
    enable_limiter(monkeypatch, FakeRedis(fail=True))
    response = api.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong"}
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "Rate limiter unavailable"}
    assert "test failure" not in response.text
    assert api.get("/health").status_code == 200
