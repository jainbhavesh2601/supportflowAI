"""Redis-backed fixed-window limits for versioned API requests."""

import hashlib
import logging
import math

from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import get_settings

logger = logging.getLogger(__name__)

_INCREMENT = """
local hits = redis.call('INCR', KEYS[1])
local ttl = redis.call('PTTL', KEYS[1])
if ttl < 0 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
  ttl = redis.call('PTTL', KEYS[1])
end
return {hits, ttl}
"""


def policy_for(method: str, path: str) -> str | None:
    fallback = "default" if path == "/api/v1" or path.startswith("/api/v1/") else None
    if method != "POST":
        return fallback
    if path == "/api/v1/auth/login":
        return "login"
    if path in {
        "/api/v1/auth/register",
        "/api/v1/invitations/accept",
        "/api/v1/organization/invitations",
    }:
        return "registration"
    if path == "/api/v1/documents":
        return "upload"
    parts = path.split("/")
    if (
        len(parts) == 7
        and parts[:4] == ["", "api", "v1", "jobs"]
        and parts[4] in {"documents", "analyses", "workflows"}
        and parts[5]
        and parts[6] == "retry"
    ):
        return "ai"
    if (
        len(parts) == 6
        and parts[:4] == ["", "api", "v1", "tickets"]
        and parts[4]
        and parts[5] in {"draft-answer", "analyses", "workflows"}
    ):
        return "ai"
    return fallback


def create_client(url: str) -> Redis:
    return Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        policy = policy_for(request.method, request.url.path)
        if policy is None:
            return await call_next(request)
        try:
            settings = get_settings()
            if not settings.rate_limit_enabled:
                return await call_next(request)
            client = getattr(request.app.state, "rate_limit_client", None)
            if client is None:
                client = create_client(settings.redis_url)
                request.app.state.rate_limit_client = client
            address = request.client.host if request.client else "unknown"
            address_hash = hashlib.sha256(address.encode("utf-8")).hexdigest()
            key = f"{settings.rate_limit_key_prefix}:{policy}:{address_hash}"
            hits, ttl_ms = await client.eval(
                _INCREMENT, 1, key, settings.rate_limit_window_seconds * 1000
            )
            if not isinstance(hits, int) or not isinstance(ttl_ms, int) or ttl_ms < 0:
                raise ValueError("Invalid rate limiter response")
            limit = getattr(settings, f"rate_limit_{policy}")
            if hits > limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded"},
                    headers={
                        "Retry-After": str(max(1, math.ceil(ttl_ms / 1000))),
                        "Cache-Control": "no-store",
                    },
                )
        except (RedisError, OSError, TimeoutError, ValueError) as exc:
            logger.warning("Rate limiter unavailable (%s)", type(exc).__name__)
            return JSONResponse(
                status_code=503,
                content={"detail": "Rate limiter unavailable"},
                headers={"Cache-Control": "no-store"},
            )
        return await call_next(request)
