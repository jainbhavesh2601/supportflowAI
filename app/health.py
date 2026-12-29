"""Dependency readiness checks; no credentials are returned to callers."""

import logging
from pathlib import Path

from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import get_engine

logger = logging.getLogger(__name__)


def database_state() -> tuple[bool, bool]:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
            try:
                current = set(
                    connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
                )
                scripts = ScriptDirectory(
                    str(Path(__file__).resolve().parent.parent / "migrations")
                )
                expected = set(scripts.get_heads())
                return True, bool(expected) and current == expected
            except (SQLAlchemyError, CommandError, OSError, ValueError) as exc:
                logger.warning("Schema readiness check failed (%s)", type(exc).__name__)
                return True, False
    except (SQLAlchemyError, OSError, ValueError) as exc:
        logger.warning("Database readiness check failed (%s)", type(exc).__name__)
        return False, False


def redis_ready() -> bool:
    try:
        with Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1
        ) as client:
            return bool(client.ping())
    except (RedisError, OSError, ValueError) as exc:
        logger.warning("Redis readiness check failed (%s)", type(exc).__name__)
        return False
