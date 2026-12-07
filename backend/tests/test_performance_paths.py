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
    assert verified_database_response(db,"roman_urdu") is None
    metric={**db,"columns":["active_employee_count"],"rows":[{"active_employee_count":6}],
            "verification":{"verified":True,"semantic_review":"confirmed_compiler","confirmed_metric":"active_employee_count"}}
    assert verified_database_response(metric,"english")=="There are currently 6 employees in the company."
    assert "6 employees" in verified_database_response(metric,"roman_urdu")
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


def test_social_and_metric_path_are_conservative():
    from app.workflows.adaptive import pure_social,eligible_metric,metric_confirmation_messages
    from app.semantic_layer.metrics import DataIntent
    assert pure_social("Hi!") == ("english","greeting")
    assert pure_social("good   morning") == ("english","greeting")
    assert pure_social("Hi, how many employees?") is None
    assert pure_social("thanks",pending=True) is None
    hint=DataIntent(simple_metric="active_employee_count")
    metadata={"users":{}}
    assert eligible_metric(hint,{},metadata)=="active_employee_count"
    assert eligible_metric(hint,{"previous_questions":["earlier request"]},metadata) is None
    assert eligible_metric(hint,{}, {}) is None
    assert eligible_metric(DataIntent(simple_metric="active_employee_count",dimensions=["role"]),{},metadata) is None
    assert "original_question" in metric_confirmation_messages("How many employees?")[1]["content"]
