"""Offline resource resolution and pool isolation tests."""
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.engine import URL
from app.company.tenant import TenantContext
from app.core.errors import PermissionDeniedError, NotConfiguredError
from app.database.resources import BusinessResource, BusinessPoolRegistry, business_tenant_scope, resolve_business_resource


def test_pool_registry_isolates_tenant_and_credentials():
    created = []
    class Engine:
        disposed = False
        def dispose(self):
            self.disposed = True
    def factory(url, **kwargs):
        engine = Engine()
        created.append(engine)
        return engine
    registry = BusinessPoolRegistry(factory, max_pools=3)
    a = TenantContext("company_a", "a"*32, 1)
    b = TenantContext("company_b", "b"*32, 1)
    url = URL.create("mariadb+pymysql", username="reader", password="fixture", database="a")
    resource = BusinessResource(a, url)
    with ThreadPoolExecutor(max_workers=8) as pool:
        engines = list(pool.map(lambda _: registry.engine(resource), range(20)))
    assert all(e is engines[0] for e in engines)
    assert registry.engine(BusinessResource(b, url)) is not engines[0]
    assert registry.engine(BusinessResource(a, url.set(password="other"))) is not engines[0]
    with pytest.raises(NotConfiguredError):
        registry.engine(BusinessResource(a, url.set(database="other")))
    assert len(created) == 3
    assert "fixture" not in repr(resource)
    registry.close()
    assert all(e.disposed for e in created)


def test_current_deployment_resolver_rejects_foreign_tenant(monkeypatch):
    from app.company import tenant, registry, binding
    from app.core import config
    approved = TenantContext("company_a", "a"*32, 1)
    settings = SimpleNamespace(business_db_user="reader", business_db_password="fixture",
        business_db_host="db", business_db_port=3306, business_db_name="approved")
    profile = object()
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_company_profile", lambda: profile)
    monkeypatch.setattr(tenant, "resolve_tenant", lambda *args: approved)
    monkeypatch.setattr(binding, "validate_deployment_binding", lambda *args: None)
    assert resolve_business_resource().url.database == "approved"
    with business_tenant_scope(approved):
        assert resolve_business_resource().tenant == approved
        with pytest.raises(PermissionDeniedError):
            with business_tenant_scope(TenantContext("company_b", "b"*32, 1)):
                pytest.fail("Foreign tenant admitted")
        with pytest.raises(PermissionDeniedError):
            with business_tenant_scope(None):
                pytest.fail("Scope cleared")
    with pytest.raises(PermissionDeniedError):
        resolve_business_resource(TenantContext("company_a", "a"*32, 2))
