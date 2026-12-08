"""Offline membership authorization against disposable application tables."""
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.company.membership import membership_allowed
from app.company.tenant import TenantContext
from app.database.models import UserApp, Role, TenantRegistration, TenantMembership


@pytest.fixture
def registry():
    engine = create_engine("sqlite://")
    for model in (UserApp, TenantRegistration, TenantMembership):
        model.__table__.create(engine)
    with Session(engine) as db:
        user = UserApp(email="fixture@example.test", password_hash="fixture", role=Role.admin, is_active=True)
        db.add(user)
        db.commit()
        yield db, user
    engine.dispose()


def test_membership_requires_active_matching_registration_and_grant(registry):
    db, user = registry
    tenant = TenantContext("company_a", "a"*32, 1)
    assert not membership_allowed(db, user, tenant, required=True)
    registration = TenantRegistration(deployment_id=tenant.deployment_id,
        company_id=tenant.company_id, profile_version=1, is_active=True)
    db.add(registration)
    db.commit()
    assert not membership_allowed(db, user, tenant, required=True)
    member = TenantMembership(deployment_id=tenant.deployment_id, user_id=user.id, is_active=True)
    db.add(member)
    db.commit()
    assert membership_allowed(db, user, tenant, required=True)
    for other in (TenantContext("company_b", "a"*32, 1),
                  TenantContext("company_a", "b"*32, 1),
                  TenantContext("company_a", "a"*32, 2)):
        assert not membership_allowed(db, user, other, required=True)
    member.is_active = False
    db.commit()
    assert not membership_allowed(db, user, tenant, required=True)
    member.is_active = True
    registration.is_active = False
    db.commit()
    assert not membership_allowed(db, user, tenant, required=True)


def test_legacy_mode_does_not_grant_inactive_user(registry):
    db, user = registry
    tenant = TenantContext("company_a", "a"*32, 1)
    assert membership_allowed(db, user, tenant, required=False)
    user.is_active = False
    assert not membership_allowed(db, user, tenant, required=False)
    assert not membership_allowed(db, user, tenant, required=True)


def test_missing_registry_fails_closed():
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        assert not membership_allowed(db, SimpleNamespace(id=1, is_active=True),
            TenantContext("company_a", "a"*32, 1), required=True)
    engine.dispose()


def test_authenticated_request_rechecks_membership_after_revocation(registry, monkeypatch):
    from fastapi.security import HTTPAuthorizationCredentials
    from app.auth import deps
    from app.core.errors import PermissionDeniedError
    db, user = registry
    tenant = TenantContext("company_a", "a"*32, 1)
    db.add(TenantRegistration(deployment_id=tenant.deployment_id,
        company_id=tenant.company_id, profile_version=1, is_active=True))
    db.commit()
    member = TenantMembership(deployment_id=tenant.deployment_id, user_id=user.id, is_active=True)
    db.add(member)
    db.commit()
    monkeypatch.setattr(deps, "decode_access_token", lambda _: {"sub":user.email})
    monkeypatch.setattr(deps, "get_company_profile", lambda: SimpleNamespace(runtime="security_v1"))
    monkeypatch.setattr(deps, "resolve_tenant", lambda: tenant)
    monkeypatch.setattr(deps, "membership_allowed",
        lambda db, user, tenant: membership_allowed(db, user, tenant, required=True))
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="fixture")
    assert deps.get_current_user(credentials, db).tenant == tenant
    member.is_active = False
    db.commit()
    with pytest.raises(PermissionDeniedError):
        deps.get_current_user(credentials, db)
