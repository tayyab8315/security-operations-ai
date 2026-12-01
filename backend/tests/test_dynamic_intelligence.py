"""Offline contracts for dynamic contextual and schema selection."""
import json
from types import SimpleNamespace

import pytest

from app.database.models import Role
from app.schema_catalog.service import load_catalog
from app.text_to_sql.schema_selection import Selection, catalog_input, resolve_selection
from app.text_to_sql.correctness import semantic_count_errors, synthetic_status_errors
from app.semantic_layer.definitions import SYNTHETIC_STATUS_COLUMNS
from app.workflows.graph import ChatWorkflow


def test_dynamic_context_and_language():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_calls = 0
    seen = []
    def chat(**kw):
        seen.append(json.loads(kw["messages"][-1]["content"]))
        return {"choices": [{"message": {"content": json.dumps({
            "route": "database", "language": "roman_urdu", "is_follow_up": True,
            "standalone_question": "List active guards assigned to the same site"
        })}}]}
    workflow.gateway = SimpleNamespace(chat=chat)
    initial = {"raw_question": "wahan jo duty krty unka btao",
               "history": [{"role": "user", "text": "Show the active guards at site A"},
                           {"role": "assistant", "text": "Private previous result"}]}
    result = workflow.node_supervisor({**initial, **workflow.node_context(initial)})
    assert result["resolved_question"] == "List active guards assigned to the same site"
    assert result["detected_language"] == "roman_urdu"
    assert seen[0]["previous_user_question"] == ["Show the active guards at site A"]
    assert "Private previous result" not in json.dumps(seen)


def test_schema_selection_rejects_unknown_tables():
    catalog = load_catalog()
    metadata = catalog_input(catalog, Role.admin)
    assert "users" in metadata
    with pytest.raises(ValueError):
        resolve_selection(Selection(tables=["no_such_table"]), catalog, metadata)


def test_schema_selection_expands_only_authorized_paths():
    catalog = load_catalog()
    metadata = catalog_input(catalog, Role.admin)
    result = resolve_selection(Selection(tables=["customers", "sites", "shifts",
                                               "shift_assignments", "users"]), catalog, metadata)
    assert set(result.tables).issubset(metadata)
    assert {"customers", "sites", "shifts", "shift_assignments", "users"}.issubset(result.tables)
    assert result.join_paths


def test_semantic_metric_preserves_confirmed_business_filters():
    assert semantic_count_errors("active_guard_count", "SELECT COUNT(*) FROM users WHERE status = 1")
    assert not semantic_count_errors("active_guard_count", "SELECT COUNT(*) FROM users WHERE role_id = 3 AND status = 1")


def test_synthetic_status_filters_are_rejected():
    assert synthetic_status_errors("SELECT COUNT(*) FROM invoice_runs i WHERE i.status = 'paid'", SYNTHETIC_STATUS_COLUMNS)
    assert not synthetic_status_errors("SELECT COUNT(*) FROM invoice_runs i", SYNTHETIC_STATUS_COLUMNS)
