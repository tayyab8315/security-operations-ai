"""Versioned intent binding tests; no model calls or business database."""
import pytest
from app.workflows.intent_contract import seal, checked_intent
from app.workflows.graph import ChatWorkflow


def state():
    return {"request_id":"test-request","conversation_id":1,"user_id":7,"role":"admin",
        "raw_question":"Count matching records","resolved_question":"Count matching records",
        "detected_language":"english","context_relation":"new","is_follow_up":False,
        "route":"database","data_intent":{"operation":"count","entity":"records","requested_filters":["eligible"]}}


def test_seal_is_bound_to_question_scope_and_constraints():
    s=state()
    s["canonical_intent"]=seal(s)
    assert checked_intent(s).advisory_data_intent.requested_filters==("eligible",)
    for changed in ({"raw_question":"Other"},{"resolved_question":"Other"},{"role":"client"},
                    {"conversation_id":2},{"data_intent":{"operation":"list"}},{"request_id":"other"}):
        with pytest.raises(ValueError):
            checked_intent({**s,**changed})


def test_changed_question_never_reaches_database():
    w=ChatWorkflow.__new__(ChatWorkflow)
    s=state()
    s.update(w.node_lock_intent(s))
    assert s["canonical_intent"]
    result=w._run_database(s,"Different request")
    assert result["status"]=="error"
    assert result["verification"]["failure_codes"]==["intent_binding_changed"]


def test_hybrid_requires_both_sources():
    w=ChatWorkflow.__new__(ChatWorkflow)
    s={**state(),"route":"hybrid","sub_db_question":"Count records"}
    assert w.node_lock_intent(s)["route"]=="technical_error"
    s["sub_doc_question"]="Find policy"
    s.update(w.node_lock_intent(s))
    contract=checked_intent(s)
    assert contract.database_question=="Count records"
    assert contract.document_question=="Find policy"


def test_missing_intent_on_real_request_fails_closed():
    w=ChatWorkflow.__new__(ChatWorkflow)
    s=state()
    assert w._run_database(s,s["resolved_question"])["status"]=="error"
