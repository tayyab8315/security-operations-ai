"""Offline recovery tests; no external provider or business database."""
import json
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.llm.structured import decide, DecisionFailure
from app.semantic_layer.metrics import DataIntent
from app.text_to_sql.schema_selection import Selection
from app.workflows.graph import ChatWorkflow
from app.workflows.intent import IntentDecision


def body(value):
    return {"choices": [{"message": {"content": value if isinstance(value, str) else json.dumps(value)}}]}


def test_unknown_metric_is_unconfirmed_not_invalid():
    assert DataIntent(simple_metric="open_shift_count", requested_filters=None).simple_metric is None
    assert Selection(tables=["shifts"], simple_metric="available_shift_count").simple_metric is None
    assert DataIntent(simple_metric="active_guard_count").simple_metric == "active_guard_count"
    assert Selection(tables=["users"], simple_metric="active_guard_count").simple_metric == "active_guard_count"


def test_unknown_metric_keeps_database_route():
    decision = IntentDecision.model_validate({"route": "database", "data_intent": {
        "operation": "count", "entity": "shifts", "simple_metric": "open_shift_count"}})
    assert decision.route == "database" and decision.data_intent.simple_metric is None


def test_retry_invalid_json_and_recover(caplog):
    responses = iter([body("not json SECRET_VALUE"), body({"route": "database"})])
    result = decide(call=lambda _: next(responses), model=IntentDecision,
                    messages=[{"role": "system", "content": "Classify"}], stage="test")
    assert result.attempts == 2 and result.repaired and result.value.route == "database"
    assert "SECRET_VALUE" not in caplog.text


def test_provider_error_does_not_retry(caplog):
    calls = []
    def call(messages):
        calls.append(messages)
        raise AppError("gemini error: HTTP 429 SECRET_VALUE")
    with pytest.raises(DecisionFailure) as exc:
        decide(call=call, model=IntentDecision,
               messages=[{"role": "system", "content": "Classify"}], stage="test")
    assert exc.value.category == "provider_error" and len(calls) == 1
    assert "http_429" in exc.value.codes
    assert "SECRET_VALUE" not in caplog.text


def test_invalid_route_fails_closed_as_technical_error():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_calls = 0
    workflow.gateway = SimpleNamespace(chat=lambda **kw: body({"route": "web"}))
    result = workflow.node_supervisor({"raw_question": "hello", "resolved_question": "hello",
                                       "detected_language": "roman_urdu"})
    assert result["route"] == "technical_error"
    assert result["routing_diagnostics"]["attempts"] == 2
    assert "Technical" in result["final_answer"]


def test_repaired_route_preserves_question_and_language():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow._llm_calls = 0
    responses = iter([body({"route": "database", "data_intent": {"requested_filters": 9}}),
                      body({"route": "database", "language": "roman_urdu",
                            "standalone_question": "List open shifts",
                            "data_intent": {"simple_metric": "open_shift_count"}})])
    workflow.gateway = SimpleNamespace(chat=lambda **kw: next(responses))
    result = workflow.node_supervisor({"raw_question": "mjhy sari open shifts dikhao",
                                       "resolved_question": "mjhy sari open shifts dikhao",
                                       "detected_language": "english"})
    assert result["route"] == "database"
    assert result["detected_language"] == "roman_urdu"
    assert result["routing_diagnostics"]["status"] == "repaired"


def test_focus_clarification_passes_through():
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    question = "Do you mean accepting bids or remaining vacancies?"
    assert workflow.node_clarify({"detected_language": "english", "clarification_question": question})["final_answer"] == question
