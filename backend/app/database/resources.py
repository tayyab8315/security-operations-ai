"""Trusted resource binding and bounded tenant-specific business pools.

Only the current approved deployment is admitted by the runtime resolver.
The pool abstraction is ready for additional reviewed resource bindings;
it does not activate arbitrary profiles or provide tenant authorization.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import RLock

from sqlalchemy.engine import URL
from app.core.errors import PermissionDeniedError, NotConfiguredError
from app.company.tenant import TenantContext

_scope: ContextVar[TenantContext | None] = ContextVar("business_tenant_scope", default=None)


@dataclass(frozen=True)
class BusinessResource:
    tenant: TenantContext
    url: URL = field(repr=False)


def resolve_business_resource(tenant=None):
    from app.company.tenant import resolve_tenant
    from app.company.registry import get_company_profile
    from app.company.binding import validate_deployment_binding
    from app.core.config import get_settings
    settings = get_settings()
    profile = get_company_profile()
    approved = resolve_tenant(settings, profile)
    requested = tenant if tenant is not None else _scope.get()
    if requested is not None and requested != approved:
        raise PermissionDeniedError("Business resource is not authorized for this deployment")
    validate_deployment_binding(settings, profile)
    url = URL.create("mariadb+pymysql", username=settings.business_db_user,
        password=settings.business_db_password, host=settings.business_db_host,
        port=settings.business_db_port, database=settings.business_db_name)
    return BusinessResource(approved, url)


@contextmanager
def business_tenant_scope(tenant):
    # Authenticate at the API boundary before entering this scope. An
    # explicitly different identity cannot fall back to the default pool.
    if tenant is not None:
        resolve_business_resource(tenant)
    previous = _scope.get()
    if previous is not None and tenant != previous:
        raise PermissionDeniedError("Cannot change tenant inside an active resource scope")
    token = _scope.set(tenant)
    try:
        yield
    finally:
        _scope.reset(token)


class BusinessPoolRegistry:
    def __init__(self, factory, *, max_pools=16):
        self._factory = factory
        self._max_pools = max_pools
        self._lock = RLock()
        self._pools = {}

    def engine(self, resource):
        # The URL is part of the private key so credential or endpoint
        # changes never reuse an earlier connection pool.
        key = (resource.tenant, resource.url)
        with self._lock:
            engine = self._pools.get(key)
            if engine is None:
                if len(self._pools) >= self._max_pools:
                    raise NotConfiguredError("Business connection pool capacity reached")
                engine = self._factory(resource.url, pool_pre_ping=True,
                    pool_recycle=1800, pool_size=5, max_overflow=5,
                    pool_timeout=10, future=True)
                self._pools[key] = engine
            return engine

    def close(self):
        with self._lock:
            engines = list(self._pools.values())
            self._pools.clear()
        for engine in engines:
            engine.dispose()
