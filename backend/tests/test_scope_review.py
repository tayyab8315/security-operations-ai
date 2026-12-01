"""Selective routing review never authorizes a disagreed retrieval."""
import json
from types import SimpleNamespace

from app.workflows.graph import ChatWorkflow


def workflow(*decisions):
    w = ChatWorkflow.__new__(ChatWorkflow)
    w._llm_calls = 0
    queue = iter(decisions)
    w.gateway = SimpleNamespace(chat=lambda **kwargs: {
        "choices": [{"message": {"content": json.dumps(next(queue))}}]})
    return w


def state(question):
    return {"raw_question": question, "resolved_question": question,
            "detected_language": "english"}


def test_scope_disagreement_fails_closed():
    w = workflow({"route": "out_of_scope"}, {"route": "database"})
    result = w.node_supervisor(state("Show open shifts"))
    assert result["route"] == "technical_error"
    assert result["routing_diagnostics"]["status"] == "routing_disagreement"
    assert w._llm_calls == 2


def test_metadata_agreement_preserves_operation():
    decision = {"route": "schema_metadata", "metadata_operation": "table_count"}
    w = workflow(decision, decision)
    result = w.node_supervisor(state("How many database tables?"))
    assert result["route"] == "schema_metadata"
    assert result["metadata_operation"] == "table_count"
    assert result["routing_diagnostics"]["scope_review"] == "agreed"


def test_ordinary_database_route_has_no_extra_review_call():
    w = workflow({"route": "database"})
    result = w.node_supervisor(state("Count all shifts"))
    assert result["route"] == "database"
    assert w._llm_calls == 1
