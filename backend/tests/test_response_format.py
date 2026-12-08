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


def test_preview_keeps_complete_rows_and_excludes_unseen_numbers():
    from app.workflows.response_evidence import database_preview, preview_text, visible_numbers
    from app.workflows.graph import _numbers_in
    import json
    db = {"rows": [{"identifier99": 42, "text": "short"},
                   {"identifier99": 98765, "text": "x" * 500}]}
    preview = database_preview(db, max_chars=150)
    assert preview["rows"] == db["rows"][:1]
    assert preview["preview_is_partial"] is True
    assert json.loads(preview_text(preview)) == preview
    assert visible_numbers(preview, [], _numbers_in) == {"2", "42"}
    assert database_preview(db, max_chars=1)["rows"] == []


def test_response_rejects_number_from_omitted_row_even_with_stale_allowlist():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_text = lambda **kwargs: "There are 98765 records."
    workflow._gateway_call = lambda **kwargs: pytest.fail("Unsupported number reached critic")
    result = workflow.node_respond({
        "route": "database", "detected_language": "english", "resolved_question": "List records",
        "db_result": {"status": "ok", "verification": {"verified": True},
                      "summary": "Verified records.", "rows": [{"n": 42}, {"n": 98765, "text": "x" * 3000}]},
        "verification": {"allowed_numbers": ["98765"]}})
    assert result["verification"]["deterministic_fallback"] is True
    assert result["verification"]["database_preview"]["preview_is_partial"]
    assert "98765" not in result["final_answer"]


def test_request_evidence_binding_blocks_mutation_and_stale_request():
    from app.workflows.intent_contract import seal
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    state = {"request_id": "test-evidence", "conversation_id": 1, "user_id": 7,
             "role": "admin", "raw_question": "Count records", "resolved_question": "Count records",
             "detected_language": "english", "context_relation": "new", "is_follow_up": False,
             "route": "database", "data_intent": {},
             "db_result": {"status": "ok", "verification": {"verified": True},
                           "rows": [{"n": 42}], "columns": ["n"], "summary": "42 records."}}
    state["canonical_intent"] = seal(state)
    state.update(workflow.node_verification(state))
    assert state["evidence_binding"]["sha256"]
    workflow._llm_text = lambda **kwargs: "42 records."
    workflow._gateway_call = lambda **kwargs: {"choices": [{"message": {"content": '{"supported": true, "issues": []}'}}]}
    assert workflow.node_respond(state)["verification"]["draft_accepted"] is True
    workflow._llm_text = lambda **kwargs: pytest.fail("Changed evidence reached generation")
    for changed in ({"db_result": {**state["db_result"], "rows": [{"n": 99}]}},
                    {"data": [{"n": 99}]}, {"request_id": "another-request"},
                    {"evidence_binding": {}}):
        result = workflow.node_respond({**state, **changed})
        assert result["route"] == "technical_error"
        assert result["verification"]["evidence_integrity"] == "failed"
        assert result["data"] == []
        assert result["db_result"] == {}


def test_document_evidence_identity_is_bound_to_current_request():
    from app.workflows.intent_contract import seal
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    state = {"request_id": "test-doc", "conversation_id": 1, "user_id": 7,
             "role": "admin", "raw_question": "Explain the policy",
             "resolved_question": "Explain the policy", "detected_language": "english",
             "context_relation": "new", "is_follow_up": False, "route": "documents",
             "data_intent": {}, "doc_result": {"status": "evidence", "chunks": [
                 {"doc_id": 1, "title": "Policy", "page": 2, "text": "Policy evidence"}]}}
    state["canonical_intent"] = seal(state)
    state.update(workflow.node_verification(state))
    workflow._llm_text = lambda **kwargs: pytest.fail("Changed citation identity reached generation")
    changed = {**state, "doc_result": {"status": "evidence", "chunks": [
        {"doc_id": 99, "title": "Policy", "page": 2, "text": "Policy evidence"}]}}
    result = workflow.node_respond(changed)
    assert result["verification"]["evidence_integrity"] == "failed"
    assert result["citations"] == [] and result["doc_result"] == {}


def test_hybrid_fallback_does_not_convert_database_text_to_document_citations():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_text = lambda **kwargs: ""
    state = {"route": "hybrid", "detected_language": "english",
             "resolved_question": "List records and policy",
             "db_result": {"status": "ok", "verification": {"verified": True},
                           "summary": "Record label [1].", "rows": [{"label": "[1]"}]},
             "doc_result": {"status": "evidence", "chunks": [
                 {"doc_id": 5, "title": "Policy", "text": "Policy evidence"}]}}
    result = workflow.node_respond(state)
    assert result["verification"]["deterministic_fallback"]
    assert result["citations"] == []
