from types import SimpleNamespace
from app.company.tenant import TenantContext
from app.core import cache


def test_redis_clients_and_keys_are_tenant_scoped(monkeypatch):
    from app.company import tenant
    current = [TenantContext("company_a", "a"*32, 1)]
    monkeypatch.setattr(tenant, "resolve_tenant", lambda: current[0])
    monkeypatch.setattr(cache, "get_settings", lambda: SimpleNamespace(redis_url="redis://fixture"))
    monkeypatch.setattr(cache, "_clients", {})
    class Client:
        closed = False
        def close(self):
            self.closed = True
    monkeypatch.setattr(cache.redis.Redis, "from_url", lambda *args, **kwargs: Client())
    a = cache.get_redis()
    key_a = cache.tenant_cache_key("schema")
    assert cache.get_redis() is a
    current[0] = TenantContext("company_b", "b"*32, 1)
    b = cache.get_redis()
    assert b is not a
    assert cache.tenant_cache_key("schema") != key_a
    cache.close_redis_clients()
    assert a.closed and b.closed
