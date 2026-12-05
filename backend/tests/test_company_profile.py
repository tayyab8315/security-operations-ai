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
