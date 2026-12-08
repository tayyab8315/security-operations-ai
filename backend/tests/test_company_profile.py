"""Offline regression checks for the first profile extraction."""
from copy import deepcopy
import json
import pytest
from app.company.registry import BUNDLED, read_profile, validate_runtime, get_company_profile
from app.semantic_layer.definitions import DEFINITIONS, SYNTHETIC_STATUS_COLUMNS
from app.semantic_layer.metrics import METRICS
from app.auth.permissions import ROLE_TABLE_GROUPS
from app.database.models import Role
from app.workflows import intent


def test_migrated_security_profile_preserves_confirmed_rules():
    profile = get_company_profile()
    assert profile.id == "security_company"
    assert len(DEFINITIONS) == 13
    assert len(SYNTHETIC_STATUS_COLUMNS) == 16
    assert METRICS["active_guard_count"]["filters"] == {"role_id": 3, "status": 1}
    assert METRICS["deployed_guard_count"]["assignment_filters"] == {"status": "deployed"}
    assert ROLE_TABLE_GROUPS[Role.admin] == "ALL"
    assert "users" not in ROLE_TABLE_GROUPS[Role.guard]
    assert "attendance_records" in profile.row_scope.tables
    assert intent.capabilities("english") == profile.capabilities["english"]


def test_unapproved_company_cannot_activate():
    profile = read_profile(BUNDLED)
    with pytest.raises(ValueError):
        validate_runtime(profile.model_copy(update={"state": "draft"}))
    with pytest.raises(ValueError):
        validate_runtime(profile.model_copy(update={"id": "textile_company", "runtime": "generic_pending"}))


def test_edited_semantics_cannot_silently_activate_legacy_runtime():
    profile = read_profile(BUNDLED)
    metrics = deepcopy(profile.metrics)
    metrics["active_guard_count"]["filters"]["role_id"] = 99
    with pytest.raises(ValueError):
        validate_runtime(profile.model_copy(update={"metrics": metrics}))


def test_routing_includes_active_company_context():
    payload = json.loads(intent.classify_input("hello", "hello", []))
    assert payload["company_context"]["id"] == "security_company"
    assert "guards" in payload["company_context"]["business_domains"]


def test_generic_metric_renderer_uses_reviewed_profile(monkeypatch):
    from types import SimpleNamespace
    from app.company import registry
    from app.semantic_layer import metrics
    from app.workflows.graph import verified_database_response
    profile = SimpleNamespace(metrics={"widget_count": {}},
        metric_response_templates={"widget_count": {"english": "There are {n} widgets."}})
    monkeypatch.setattr(registry, "get_company_profile", lambda: profile)
    monkeypatch.setattr(metrics, "get_company_profile", lambda: profile)
    db = {"status":"ok", "rows":[{"widget_count":7}], "columns":["widget_count"],
          "verification":{"verified":True,"semantic_review":"confirmed_compiler","confirmed_metric":"widget_count"}}
    assert verified_database_response(db,"english") == "There are 7 widgets."
    assert verified_database_response(db,"roman_urdu") is None
    profile.metric_response_templates = {}
    assert verified_database_response(db,"english") is None


@pytest.mark.parametrize("template", ["No number", "{n} {n}", "{n.real}", "{n!r}", "{n:04d}", "{other}"])
def test_metric_template_rejects_unsafe_or_ambiguous_fields(template):
    from app.company.registry import CompanyProfile
    payload = read_profile(BUNDLED).model_dump()
    payload["metric_response_templates"]["active_employee_count"]["english"] = template
    with pytest.raises(ValueError):
        CompanyProfile.model_validate(payload)
