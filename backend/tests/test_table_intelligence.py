import json

import pytest

from app.schema_catalog.intelligence import (
    BatchMeaning, check_batch, discovery_batches, generate_review_draft,
    provider_inventory, structural_digest, structural_inventory,
)


def fixture():
    return {"tables": [
        {"name": "orders", "primary_key": ["id"], "columns": [
            {"name": "id", "type": "INT", "nullable": False},
            {"name": "api_key", "type": "TEXT", "default": "PRIVATE_VALUE"},
            {"name": "salary", "type": "DECIMAL", "sensitive": {"sensitive": True}},
        ]},
        {"name": "items", "primary_key": ["order_id", "line"], "columns": [
            {"name": "order_id", "type": "INT"}, {"name": "line", "type": "INT"},
        ], "foreign_keys": [{"columns": [{"column": "order_id", "referenced_table": "orders", "referenced_column": "id"}]}]},
        {"name": "events", "columns": [{"name": "event", "type": "TEXT"}]},
        {"name": "api_tokens", "columns": [{"name": "id", "type": "INT"}]},
    ]}


def test_inventory_preserves_composite_and_keyless_tables():
    data = fixture()
    inv = structural_inventory(data)
    assert len(inv) == 4
    assert inv["items"]["primary_key"] == ["order_id", "line"]
    assert inv["items"]["identity_kind"] == "composite"
    assert inv["events"]["identity_kind"] == "keyless"
    assert "PRIVATE_VALUE" not in json.dumps(inv)
    assert structural_digest(inv) == structural_digest(structural_inventory({"tables": list(reversed(data["tables"]))}))
    data["tables"][0]["columns"][0]["type"] = "BIGINT"
    assert structural_digest(inv) != structural_digest(structural_inventory(data))


def test_provider_visibility_is_explicit_and_secret_free():
    inv = structural_inventory(fixture())
    approved = {name: set(spec["columns"]) for name, spec in inv.items()}
    visible = provider_inventory(inv, approved)
    assert "api_tokens" not in visible
    assert set(visible["orders"]["columns"]) == {"id"}
    assert visible["items"]["primary_key"] == ["order_id", "line"]
    assert len(visible["items"]["foreign_keys"]) == 1
    visible = provider_inventory(inv, {"items": {"line"}})
    assert visible["items"]["primary_key"] == []
    assert visible["items"]["identity_kind"] == "unavailable"
    assert visible["items"]["foreign_keys"] == []


def test_batches_cover_every_table_without_truncation():
    data = {"tables": [{"name": f"table_{i}", "columns": [{"name": "id", "type": "INT"}]}
                       for i in range(101)]}
    inv = structural_inventory(data)
    visible = provider_inventory(inv, {name: {"id"} for name in inv})
    batches = list(discovery_batches(visible))
    assert len(batches) == 26
    assert sum(len(b) for b in batches) == 101
    assert set().union(*(set(b) for b in batches)) == set(inv)
    with pytest.raises(ValueError, match="exceeds"):
        list(discovery_batches(visible, max_chars=10))


def test_proposals_cover_all_eligible_tables_and_never_activate():
    data = fixture()
    inv = structural_inventory(data)
    calls = []
    def call(messages):
        batch = json.loads(messages[-1]["content"])
        calls.append(batch)
        assert "api_key" not in messages[-1]["content"]
        assert "salary" not in messages[-1]["content"]
        assert "PRIVATE_VALUE" not in messages[-1]["content"]
        meanings = {name: {"business_meaning": "Proposed purpose", "row_grain": "Unconfirmed",
                           "column_meanings": {c: "Proposed meaning" for c in spec["columns"]},
                           "synonyms": [], "review_questions": ["Confirm meaning?"]}
                    for name, spec in batch.items()}
        return {"choices": [{"message": {"content": json.dumps({"tables": meanings})}}]}
    draft = generate_review_draft(data, approved_columns={n: set(s["columns"]) for n, s in inv.items()}, call=call)
    assert draft["state"] == "unconfirmed"
    assert draft["table_count"] == 4 and draft["proposed_table_count"] == 3
    assert draft["tables"]["api_tokens"]["state"] == "excluded_from_provider"
    assert draft["tables"]["items"]["state"] == "pending_review"
    assert calls


def test_incomplete_proposal_rejected():
    with pytest.raises(ValueError, match="every supplied table"):
        check_batch(BatchMeaning(tables={}), {"orders": {"columns": {"id": {}}}})


def test_bundled_catalog_all_tables_and_relationships():
    from pathlib import Path
    source = Path(__file__).resolve().parents[2] / "docs/schema_catalog.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    inv = structural_inventory(data)
    assert set(inv) == {t["name"] for t in data["tables"]}
    assert len(inv) == data["table_count"]
    assert sum(len(t["foreign_keys"]) for t in inv.values()) == data["foreign_key_count"]


def test_complete_bundled_catalog_discovery_with_scripted_provider():
    """Full 101-table pipeline coverage, not real AI business knowledge."""
    from app.core.config import get_settings
    from app.database.models import Role
    from app.schema_catalog.service import load_catalog
    from app.semantic_layer.table_registry import current_binding
    data=json.loads(get_settings().catalog_file.read_text(encoding="utf-8"))
    catalog=load_catalog()
    expected,visible=current_binding(catalog)
    approved={name:{c.name for c in catalog.visible_columns(Role.admin,name)}
              for name in catalog.table_names() if catalog.role_can_access_table(Role.admin,name)}
    received=set()
    def scripted(messages):
        batch=json.loads(messages[-1]["content"])
        assert not (received & set(batch))
        for name, spec in batch.items():
            assert spec==visible[name]
        received.update(batch)
        meanings={name:{"business_meaning":"Synthetic fixture description",
            "row_grain":"Synthetic fixture grain",
            "column_meanings":{col:"Synthetic fixture column" for col in spec["columns"]},
            "synonyms":[],"review_questions":["Independent review required"]}
            for name,spec in batch.items()}
        return {"choices":[{"message":{"content":json.dumps({"tables":meanings})}}]}
    draft=generate_review_draft(data,approved_columns=approved,call=scripted)
    assert len(draft["tables"])==101
    assert draft["proposed_table_count"]==len(visible)==100
    assert received==set(visible)
    assert draft["schema_digest"]==expected["schema_digest"]
    assert draft["scope_digest"]==expected["scope_digest"]
    assert draft["state"]=="unconfirmed"
    assert draft["tables"]["password_reset_tokens"]["state"]=="excluded_from_provider"
