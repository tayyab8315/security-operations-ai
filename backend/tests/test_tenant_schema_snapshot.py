"""Offline regressions for tenant-specific schema and permission snapshots."""
import json
from copy import deepcopy
from types import SimpleNamespace

from app.company.tenant import TenantContext
from app.company.registry import read_profile, BUNDLED
from app.database.models import Role


def test_catalog_and_permission_cache_use_same_bound_content(monkeypatch):
    from app.schema_catalog import snapshot, service
    from app.auth import permissions
    profile = read_profile(BUNDLED)
    def data(column):
        return json.dumps({"database":"fixture","tables":[{"name":"users",
            "columns":[{"name":column,"type":"int"}]}]}).encode()
    active = [TenantContext(profile.id, "a"*32, profile.version), data("first"), profile.model_dump_json()]
    monkeypatch.setattr(snapshot, "active_catalog_snapshot", lambda: tuple(active))
    first = service.load_catalog()
    first_index = permissions.load_catalog_index()
    assert first.table("users").column_names() == ["first"]
    assert permissions.check_column_access(Role.admin,"users","first",first_index).allowed
    first.tables.clear()
    first_index.tables.clear()
    assert service.load_catalog().table("users") is not None
    assert permissions.load_catalog_index().tables == {"users"}
    active[0] = TenantContext(profile.id,"b"*32,profile.version)
    active[1] = data("second")
    assert service.load_catalog().table("users").column_names() == ["second"]
    assert not permissions.check_column_access(Role.admin,"users","first").allowed
    assert permissions.check_column_access(Role.admin,"users","second").allowed
    active[1] = data("third")
    assert service.load_catalog().table("users").column_names() == ["third"]


def test_runtime_metadata_accessors_do_not_use_import_time_profile(monkeypatch):
    from app.semantic_layer import definitions, metrics
    from app.text_to_sql import schema_selection
    active = SimpleNamespace(definitions=[{"term":"widgets","aliases":[]}],
        status_vocabularies={"widgets.state":{"active":1}}, synthetic_status_columns=["widgets.status"],
        term_table_synonyms={"widget":["widgets"]}, metrics={"widget_count":{"required_tables":["widgets"]}})
    monkeypatch.setattr(definitions,"get_company_profile",lambda:active)
    monkeypatch.setattr(metrics,"get_company_profile",lambda:active)
    assert definitions.relevant_definitions("widgets") == active.definitions
    assert definitions.get_synthetic_status_columns() == {"widgets.status"}
    assert metrics.confirmed_metric("widget_count") == "widget_count"
    assert metrics.confirmed_metric("active_guard_count") is None
    assert schema_selection.get_metrics() == active.metrics
    active.metrics = {"other_count":{}}
    assert schema_selection.get_metrics() == {"other_count":{}}
    assert metrics.confirmed_metric("widget_count") is None
