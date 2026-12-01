"""Regression tests for original intent and direct SQL lineage."""
import json
from types import SimpleNamespace

import sqlglot

from app.database.models import Role
from app.schema_catalog.service import load_catalog
from app.text_to_sql.correctness import semantic_count_errors, aggregate_lineage_errors
from app.text_to_sql.schema_selection import selection_messages
from app.workflows.graph import ChatWorkflow


def test_active_guard_metric_rejects_deployment_condition():
    wrong = ("SELECT COUNT(DISTINCT u.user_id) AS n FROM users u JOIN shift_assignments sa "
             "ON sa.user_id = u.user_id WHERE u.role_id = 3 AND u.status = 1 AND sa.status = 'deployed'")
    assert semantic_count_errors("active_guard_count", wrong)
    assert not semantic_count_errors("active_guard_count", "SELECT COUNT(*) AS n FROM users WHERE role_id = 3 AND status = 1")
    assert not semantic_count_errors("deployed_guard_count", wrong)
    assert semantic_count_errors("deployed_guard_count", wrong.replace(" AND sa.status = 'deployed'", ""))


def test_left_join_foreign_key_count_bypasses_eligibility():
    bad = ("SELECT c.name, COUNT(DISTINCT sa.user_id) AS n FROM customers c "
           "LEFT JOIN sites s ON c.customer_id=s.customer_id "
           "LEFT JOIN shifts sh ON s.site_id=sh.site_id "
           "LEFT JOIN shift_assignments sa ON sh.shift_id=sa.shift_id AND sa.status='deployed' "
           "LEFT JOIN users u ON sa.user_id=u.user_id AND u.role_id=3 AND u.status=1 GROUP BY c.customer_id,c.name")
    catalog = load_catalog()
    assert aggregate_lineage_errors(sqlglot.parse_one(bad, read="mysql"), catalog)
    good = bad.replace("COUNT(DISTINCT sa.user_id)", "COUNT(DISTINCT u.user_id)")
    assert not aggregate_lineage_errors(sqlglot.parse_one(good, read="mysql"), catalog)


def test_schema_selection_receives_original_question_and_intent():
    msg = selection_messages("Count deployed guards", {}, [], original_question="kitny active guards hain",
                             data_intent={"simple_metric": "active_guard_count"})
    payload = json.loads(msg[-1]["content"])
    assert payload["original_question"] == "kitny active guards hain"
    assert payload["advisory_intent"]["simple_metric"] == "active_guard_count"


def test_workflow_passes_original_question_to_sql():
    w = ChatWorkflow.__new__(ChatWorkflow)
    seen = {}
    def ask(question, **kwargs):
        from app.text_to_sql.engine import QueryOutcome
        seen.update(kwargs)
        return QueryOutcome(status="ok", question=question)
    w.engine = SimpleNamespace(ask=ask)
    w._run_database({"role": Role.admin.value, "raw_question": "kitny active guards hain",
                     "data_intent": {"simple_metric": "active_guard_count"}}, "Count active guards")
    assert seen["original_question"] == "kitny active guards hain"
    assert seen["data_intent"]["simple_metric"] == "active_guard_count"
