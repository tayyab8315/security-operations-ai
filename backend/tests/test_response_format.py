"""Offline route format and response-node regression checks."""
from types import SimpleNamespace

import pytest

from app.workflows.graph import ChatWorkflow
from app.workflows.response_format import route_format_error


@pytest.mark.parametrize("draft", [
    "**Database Facts** There is 1 guard.",
    "There is 1 guard. **Document Facts** No additional information provided.",
    "There is 1 guard.\nDocuments: insufficient evidence.",
    "There is 1 guard. [1]",
    "| name | count |\n| A | 1 |",
])
def test_database_format_rejects_unnecessary_sections(draft):
    assert route_format_error("database", draft)


def test_route_specific_headings():
    assert route_format_error("database", "There is 1 active guard.") is None
    assert route_format_error("documents", "Employees get 14 days [1].") is None
    assert route_format_error("documents", "**Database Facts:** No data")
    assert route_format_error("hybrid", "**Database Facts** 1 guard.\n**Document Facts** Policy [1].") is None


def test_database_response_retries_and_falls_back_without_document_facts():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    prompts = []
    workflow._llm_calls = 0

    def respond(**kwargs):
        prompts.append(kwargs)
        return "**Database Facts** There is 1 guard. **Document Facts** No information provided."

    workflow._llm_text = respond
    workflow.gateway = SimpleNamespace(chat=lambda **kwargs: pytest.fail("Invalid format reached semantic critic"))
    result = workflow.node_respond({
        "detected_language": "english", "route": "database",
        "resolved_question": "How many active guards are there?",
        "db_result": {"status": "ok", "verification": {"verified": True}, "summary": "There is 1 active guard.",
                      "rows": [{"active_guards": 1}]},
        "doc_result": {"status": "evidence", "chunks": [{"title": "Previous turn",
            "text": "Unrelated document evidence"}]},
        "verification": {"allowed_numbers": ["1"]},
    })
    assert len(prompts) == 2
    assert all("DATABASE FACTS" in p["user"] for p in prompts)
    assert all("Unrelated document evidence" not in p["user"] for p in prompts)
    assert result["final_answer"] == "There is 1 active guard."
    assert result["citations"] == []
    assert result["verification"]["deterministic_fallback"] is True


def test_database_response_accepts_clean_draft():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_calls = 0
    workflow._llm_text = lambda **kwargs: "There is 1 active guard."
    workflow.gateway = SimpleNamespace(chat=lambda **kwargs: {
        "choices": [{"message": {"content": '{"supported": true, "issues": []}'}}]
    })
    result = workflow.node_respond({
        "detected_language": "english", "route": "database",
        "resolved_question": "How many active guards?",
        "db_result": {"status": "ok", "verification": {"verified": True}, "summary": "Result: active_guards = 1.",
                      "rows": [{"active_guards": 1}]},
        "verification": {"allowed_numbers": ["1"]},
    })
    assert result["final_answer"] == "There is 1 active guard."
    assert result["verification"]["draft_accepted"] is True
    assert result["citations"] == []


def test_unverified_ok_database_payload_never_becomes_response_evidence():
    from app.workflows.graph import ChatWorkflow
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    def forbidden(**kwargs):
        raise AssertionError("Unverified database rows must not reach generation")
    workflow._llm_text = forbidden
    state = {"route":"database", "detected_language":"english",
             "resolved_question":"Count records",
             "db_result":{"status":"ok", "rows":[{"n":98765}], "columns":["n"],
                          "summary":"98765 records", "sql":"SELECT 98765",
                          "verification":{"verified":False}}}
    verification = workflow.node_verification(state)
    assert verification["data"] == []
    assert verification["db_result"]["status"] == "error"
    assert verification["db_result"]["sql"] is None
    assert "98765" not in verification["verification"]["allowed_numbers"]
    result = workflow.node_respond(state)
    assert result["route"] == "technical_error"
    assert "98765" not in result["final_answer"]
