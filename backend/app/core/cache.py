"""Redis cache client (health-checked; real PING)."""
from __future__ import annotations

import redis
from threading import RLock

from app.core.config import get_settings

_clients = {}
_lock = RLock()


def get_redis() -> redis.Redis:
    from app.company.tenant import resolve_tenant
    from app.core.errors import NotConfiguredError
    settings = get_settings()
    key = (resolve_tenant(), settings.redis_url)
    with _lock:
        if key not in _clients:
            if len(_clients) >= 16:
                raise NotConfiguredError("Redis client capacity reached")
            _clients[key] = redis.Redis.from_url(settings.redis_url, socket_timeout=5)
        return _clients[key]


def tenant_cache_key(key: str) -> str:
    from app.company.tenant import resolve_tenant
    tenant = resolve_tenant()
    return f"tenant:{tenant.company_id}:{tenant.deployment_id}:{key}"


def close_redis_clients():
    with _lock:
        clients = list(_clients.values())
        _clients.clear()
    for client in clients:
        client.close()


def redis_health() -> dict:
    try:
        pong = get_redis().ping()
        return {"status": "up" if pong else "down"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "error": type(exc).__name__}
