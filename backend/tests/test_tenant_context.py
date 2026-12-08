"""Offline tenant identity foundation tests."""
from types import SimpleNamespace
import pytest
from app.company.tenant import resolve_tenant, validate_token_tenant
from app.core.errors import AuthError


def fixture():
    settings = SimpleNamespace(company_deployment_id="", business_db_host="db",
        business_db_port=3306, business_db_name="business", app_db_host="app",
        app_db_port=5432, app_db_name="application", qdrant_documents_collection="docs")
    profile = SimpleNamespace(id="security_company", version=1, state="approved",
                              runtime="security_v1")
    return settings, profile


def test_tenant_identity_changes_with_resource_namespace():
    settings, profile = fixture()
    first = resolve_tenant(settings, profile)
    assert first == resolve_tenant(settings, profile)
    settings.business_db_name = "other"
    assert first != resolve_tenant(settings, profile)
    settings.company_deployment_id = "a" * 32
    assert resolve_tenant(settings, profile).deployment_id == "a" * 32


def test_token_tenant_binding_fails_closed():
    settings, profile = fixture()
    tenant = resolve_tenant(settings, profile)
    validate_token_tenant(tenant.claims(), tenant)
    for payload in ({}, {"company_id": tenant.company_id},
                    {**tenant.claims(), "deployment_id": "b"*32},
                    {**tenant.claims(), "company_id": "other"}):
        with pytest.raises(AuthError):
            validate_token_tenant(payload, tenant)
    validate_token_tenant({}, tenant, allow_legacy=True)
    with pytest.raises(AuthError):
        validate_token_tenant({"company_id": tenant.company_id}, tenant, allow_legacy=True)


def test_checkpoint_namespaces_differ_by_deployment(monkeypatch):
    from app.workflows.memory import thread_id_for
    import app.company.tenant as module
    settings, profile = fixture()
    monkeypatch.setattr(module, "resolve_tenant", lambda: resolve_tenant(settings, profile))
    first = thread_id_for(1)
    settings.company_deployment_id = "c"*32
    assert thread_id_for(1) != first
    assert thread_id_for(2) != thread_id_for(1)


def test_pilot_identity_uses_approved_binding_and_rejects_drafts():
    settings, profile = fixture()
    profile.runtime = "generic_pilot"
    profile.pilot_binding = {"deployment_id": "d"*32}
    assert resolve_tenant(settings, profile).deployment_id == "d"*32
    profile.state = "draft"
    with pytest.raises(ValueError):
        resolve_tenant(settings, profile)


def test_signed_token_is_rejected_after_deployment_change(monkeypatch):
    import app.auth.security as security
    import app.company.registry as registry
    settings, profile = fixture()
    settings.jwt_secret = "test-only-secret-" * 3
    settings.jwt_algorithm = "HS256"
    settings.jwt_expire_minutes = 60
    settings.company_require_bound_tokens = True
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_company_profile", lambda: profile)
    token = security.create_access_token(subject="test@example.invalid", role="admin")
    assert security.decode_access_token(token)["company_id"] == profile.id
    settings.company_deployment_id = "e"*32
    with pytest.raises(AuthError):
        security.decode_access_token(token)
