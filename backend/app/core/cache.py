"""Redis cache client (health-checked; real PING)."""
from __future__ import annotations

import redis

from app.core.config import get_settings

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=5)
    return _client


def redis_health() -> dict:
    try:
        pong = get_redis().ping()
        return {"status": "up" if pong else "down"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "error": type(exc).__name__}
