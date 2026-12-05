"""Independent second-domain metadata fixture (no business DB or model call)."""
import json
import pytest
from app.company.registry import read_profile, validate_runtime
from app.onboarding.discovery import discover_catalog, write_draft, candidate_url


class TextileInspector:
    def get_table_names(self):
        return ["production_orders", "machines"]

    def get_pk_constraint(self, name):
        return {"constrained_columns": ["machine_id" if name == "machines" else "order_id"]}

    def get_columns(self, name):
        columns = ["machine_id", "status"] if name == "machines" else ["order_id", "machine_id", "api_key"]
        return [{"name": col, "type": "INTEGER", "nullable": False} for col in columns]

    def get_foreign_keys(self, name):
        return [] if name == "machines" else [
            {"name": "fk_machine", "constrained_columns": ["machine_id"],
             "referred_table": "machines", "referred_columns": ["machine_id"], "referred_schema": None},
            {"name": "fk_external", "constrained_columns": ["order_id"],
             "referred_table": "orders", "referred_columns": ["id"], "referred_schema": "external"},
        ]

    def get_unique_constraints(self, name):
        return []

    def get_indexes(self, name):
        return []


def test_discovery_creates_only_inactive_private_metadata(tmp_path):
    catalog = discover_catalog(TextileInspector(), "textile_demo")
    assert catalog["table_count"] == 2 and catalog["foreign_key_count"] == 1
    orders = next(t for t in catalog["tables"] if t["name"] == "production_orders")
    assert orders["unreviewed_external_relationships"] == 1
    assert all(c["sensitive"]["sensitive"] for t in catalog["tables"] for c in t["columns"])
    assert orders["columns"][2]["sensitive"]["category"] == "password/credential"
    folder = write_draft("textile_demo", "Textile Demo", "manufacturing", catalog, root=tmp_path)
    profile = read_profile(folder / "profile.draft.json")
    assert profile.state == "draft" and profile.metrics == {} and profile.role_table_groups == {}
    assert json.loads((folder / "schema_catalog.draft.json").read_text()) == catalog
    with pytest.raises(ValueError):
        validate_runtime(profile)
    with pytest.raises(FileExistsError):
        write_draft("textile_demo", "Textile Demo", "manufacturing", catalog, root=tmp_path)


def test_active_company_and_path_traversal_rejected(tmp_path):
    for name in ("security_company", "../another_company"):
        with pytest.raises(ValueError):
            write_draft(name, "Name", "Industry", {}, root=tmp_path)


def test_candidate_does_not_fall_back_to_active_credentials(monkeypatch):
    for name in ("ONBOARD_DB_HOST", "ONBOARD_DB_NAME", "ONBOARD_DB_USER", "ONBOARD_DB_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError):
        candidate_url()
