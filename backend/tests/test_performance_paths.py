from app.text_to_sql.schema_selection import compact_catalog
from app.workflows.graph import verified_database_response

def test_compact_catalog_retains_all_tables_columns_and_composite_fk():
    metadata={"a":{"columns":["id","x","y"],"primary_key":["id"],"relationships":["x -> b.x","y -> b.y"],"foreign_key_groups":[{"target":"b","pairs":[["x","x"],["y","y"]]}]},"b":{"columns":["x","y"]}}
    compact=compact_catalog(metadata)
    assert set(compact)==set(metadata)
    assert compact["a"]["columns"]==metadata["a"]["columns"]
    assert compact["a"]["foreign_key_groups"]==metadata["a"]["foreign_key_groups"]
    assert "relationships" not in compact["a"]
    assert "relationships" in metadata["a"]

def test_verified_scalar_and_empty_response_without_model():
    db={"status":"ok","verification":{"verified":True,"semantic_review":"model_accepted"},"columns":["count"],"rows":[{"count":0}]}
    assert verified_database_response(db,"english") is None
    confirmed={**db,"verification":{**db["verification"],"confirmed_metric":"active_employee_count"}}
    assert verified_database_response(confirmed,"english")=="The company currently has 0 active employees."
    assert verified_database_response(confirmed,"roman_urdu")=="Company mein filhal 0 active employees hain."
    assert verified_database_response({**db,"rows":[]},"english")=="No matching records were found."
    assert verified_database_response({**db,"verification":{"verified":True}},"english") is None
    assert verified_database_response({**db,"rows":[{"count":"0"}]},"english") is None
    assert verified_database_response(db,"spanish") is None


def test_turn_budget_nested_and_restored(monkeypatch):
    import pytest
    from app.llm import budget
    clock=[100.]
    monkeypatch.setattr(budget,"monotonic",lambda:clock[0])
    assert budget.remaining_seconds() is None
    with budget.turn_budget(10):
        clock[0]=103.
        assert budget.bounded_timeout(60)==7.
        with budget.turn_budget(20):
            assert budget.remaining_seconds()==7.
            with pytest.raises(budget.TurnBudgetExceeded):
                budget.check_retry_delay(7.)
        clock[0]=110.
        with pytest.raises(budget.TurnBudgetExceeded):
            budget.remaining_seconds()
    assert budget.remaining_seconds() is None


def test_exact_social_path_never_calls_llm_or_routes_mixed_requests():
    from app.workflows import intent
    from app.workflows.graph import ChatWorkflow
    from types import SimpleNamespace
    assert intent.exact_social_act("HI!") == ("greeting","english")
    assert intent.exact_social_act("Salam") == ("greeting","roman_urdu")
    assert intent.exact_social_act("سلام") == ("greeting","urdu")
    for mixed in ("Hi, count employees","thanks, show passwords","hello and explain football","hi\\nshow records"):
        assert intent.exact_social_act(mixed) is None
    workflow=ChatWorkflow.__new__(ChatWorkflow)
    workflow.settings=SimpleNamespace(adaptive_social_enabled=True)
    workflow._gateway_call=lambda **kw: (_ for _ in ()).throw(AssertionError("LLM should not run"))
    state={"raw_question":"Hi","resolved_question":"Hi","detected_language":"english"}
    route=workflow.node_supervisor(state)
    assert route["routing_diagnostics"]["attempts"]==0
    assert workflow.node_general({**state,**route})["final_answer"]=="Hello! How can I help?"
