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
    assert eligible_metric(DataIntent(simple_metric="active_employee_count",requested_filters=["currently employed"]),{},metadata)=="active_employee_count"
    assert eligible_metric(hint,{"previous_questions":["earlier request"]},metadata) is None
    assert eligible_metric(hint,{}, {}) is None
    assert eligible_metric(DataIntent(simple_metric="active_employee_count",dimensions=["role"]),{},metadata) is None
    assert "original_question" in metric_confirmation_messages("How many employees?")[1]["content"]


def test_joint_planning_single_catalog_and_required_tables():
    import json
    import pytest
    from app.database.models import Role
    from app.schema_catalog.service import load_catalog
    from app.text_to_sql.schema_selection import catalog_input
    from app.text_to_sql.joint_planning import JointPlan, joint_messages, check_joint
    cat=load_catalog()
    metadata=catalog_input(cat,Role.admin)
    plan=JointPlan.model_validate({"requirements":{"outputs":["vendor count"],"simple_metric":None,
        "percentage_outputs":[],"instructions":["Count all vendors"],
        "physical_aggregates":[{"table":"vendors","operation":"count","output_index":0}]},
        "selection":{"tables":["vendors"],"explicit_projection_count":1}})
    check_joint(plan,cat,metadata)
    payload=json.loads(joint_messages("Count vendors",metadata,[],symbolic_enabled=False)[1]["content"])
    assert set(payload["authorized_catalog"])==set(metadata)
    with pytest.raises(ValueError):
        check_joint(plan.model_copy(update={"selection":plan.selection.model_copy(update={"tables":["users"]})}),cat,metadata)
    with pytest.raises(ValueError):
        check_joint(plan.model_copy(update={"selection":plan.selection.model_copy(update={"needs_clarification":True})}),cat,metadata)


def test_adaptive_social_routing_no_gateway_or_retrieval():
    from types import SimpleNamespace
    from app.workflows.graph import ChatWorkflow
    w=ChatWorkflow.__new__(ChatWorkflow)
    w.settings=SimpleNamespace(adaptive_execution_enabled=True)
    w._llm_calls=0
    def forbidden(**kw):
        raise AssertionError("A pure greeting must not call the model")
    w.gateway=SimpleNamespace(chat=forbidden)
    state={"raw_question":"Hi","resolved_question":"Hi","detected_language":"english"}
    decision=w.node_supervisor(state)
    result=w.node_general({**state,**decision})
    assert decision["route"]=="general" and result["final_answer"]=="Hello! How can I help?"
    assert w._llm_calls==0


def test_document_insufficient_evidence_stops_before_review():
    from types import SimpleNamespace
    from app.workflows.graph import ChatWorkflow
    w=ChatWorkflow.__new__(ChatWorkflow)
    w.settings=SimpleNamespace(adaptive_execution_enabled=True)
    calls=[]
    w._llm_text=lambda **kw:(calls.append(kw["task"]) or "INSUFFICIENT_EVIDENCE")
    state={"route":"documents","detected_language":"english","resolved_question":"What is the policy?",
        "doc_result":{"status":"evidence","chunks":[{"title":"Policy","text":"Unrelated evidence","doc_id":1}]},
        "verification":{"allowed_numbers":[]}}
    result=w.node_respond(state)
    assert calls==["response"]
    assert result["verification"]["reflection_status"]=="insufficient_evidence"
    assert not result["citations"]
    assert result["verification"]["evidence_sufficiency"]=="insufficient"


def test_compact_metric_engine_uses_only_one_planning_call(monkeypatch):
    import json
    from types import SimpleNamespace
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.core.config import get_settings
    calls=[]
    class Gateway:
        def chat(self,*,task,messages,**kwargs):
            calls.append(task)
            assert task=="planning"
            assert "registered_metrics" in messages[-1]["content"]
            assert "authorized_catalog" not in messages[-1]["content"]
            return {"choices":[{"message":{"content":json.dumps({"metric":"active_employee_count"})}}]}
    def execute(sql):
        assert "status = 1" in sql
        return SimpleNamespace(rows=[{"active_employee_count":6}],columns=["active_employee_count"],truncated=False,row_count=1)
    monkeypatch.setattr(engine,"execute_sql",execute)
    settings=get_settings().model_copy(update={"adaptive_execution_enabled":True,"sql_symbolic_enabled":True,
        "sql_schema_drift_check":False,"sql_semantic_requirements_enabled":True})
    out=engine.TextToSQLEngine(settings=settings,gateway=Gateway()).ask("How many employees are still employed?",
        role=Role.admin,data_intent={"simple_metric":"active_employee_count","requested_filters":["currently employed"]})
    assert out.status=="ok",out.error
    assert out.verification["semantic_review"]=="confirmed_compiler"
    assert out.verification["schema_selection_recovery"]=="compact_metric"
    assert calls==["planning"]
    assert out.rows==[{"active_employee_count":6}]


def test_joint_engine_keeps_independent_sql_review(monkeypatch):
    import json
    from types import SimpleNamespace
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.core.config import get_settings
    calls=[]
    class Gateway:
        def chat(self,*,task,messages,**kwargs):
            calls.append(task)
            if task=="planning":
                assert "SAME response" in messages[0]["content"]
                value={"requirements":{"outputs":["role_code"],"simple_metric":None,
                    "percentage_outputs":[],"instructions":["List role codes"]},
                    "selection":{"tables":["roles"],"explicit_projection_count":1}}
            elif task=="sql":
                value={"plan":{"intent":"list","tables":["roles"],"expected_columns":["role_code"]},
                    "sql":"SELECT role_code FROM roles"}
            else:
                assert task=="verification"
                value={"accepted":True,"reason":"Matches original request"}
            return {"choices":[{"message":{"content":json.dumps(value)}}]}
    monkeypatch.setattr(engine,"execute_sql",lambda sql:SimpleNamespace(
        rows=[{"role_code":"guard"}],columns=["role_code"],truncated=False,row_count=1))
    settings=get_settings().model_copy(update={"adaptive_execution_enabled":True,"sql_joint_planning_enabled":True,
        "sql_symbolic_enabled":False,"sql_schema_drift_check":False,"sql_semantic_requirements_enabled":True})
    out=engine.TextToSQLEngine(settings=settings,gateway=Gateway()).ask("List role codes",role=Role.admin)
    assert out.status=="ok",out.error
    assert out.verification["schema_selection_recovery"]=="joint_planning"
    assert out.verification["semantic_review"]=="model_accepted"
    assert calls==["planning","sql","verification"]
