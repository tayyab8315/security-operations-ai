import json
import pytest
from app.core.errors import AppError
from app.llm.structured import DecisionFailure
from app.text_to_sql.retry_policy import review_candidate, review_fingerprint, should_reselect, required_physical_tables
from app.text_to_sql.requirements import Requirements

MESSAGES = [{"role":"system","content":"Review"},{"role":"user","content":"Original intent and SQL"}]


def response(value):
    return {"choices":[{"message":{"content":json.dumps(value)}}]}


def test_only_schema_scope_failure_reselects():
    for stage in ("generation","execution","semantic_validation","semantic_review","result_verification"):
        assert not should_reselect(stage,[],already_reselected=False,locked_metric=None)
    assert should_reselect("semantic_validation",["selected_schema_mismatch"],already_reselected=False,locked_metric=None)
    assert not should_reselect("semantic_validation",["selected_schema_mismatch"],already_reselected=True,locked_metric=None)
    assert not should_reselect("semantic_validation",["selected_schema_mismatch"],already_reselected=False,locked_metric="active_guard_count")


def test_review_repairs_format_not_negative_verdict():
    calls=[]
    values=iter([{"accepted":"true","reason":"wrong type"},{"accepted":False,"reason":"wrong total"}])
    def call(messages):
        calls.append(messages)
        return response(next(values))
    result=review_candidate(call,MESSAGES)
    assert result["accepted"] is False and len(calls)==2
    assert "previous output failed validation" in calls[1][0]["content"]
    calls.clear()
    assert review_candidate(lambda m: calls.append(m) or response({"accepted":False,"reason":"wrong"}),MESSAGES)["accepted"] is False
    assert len(calls)==1


def test_review_provider_error_not_retried():
    calls=[]
    def call(messages):
        calls.append(messages)
        raise AppError("HTTP 429")
    with pytest.raises(DecisionFailure) as exc:
        review_candidate(call,MESSAGES)
    assert exc.value.category=="provider_error" and len(calls)==1


def test_fingerprint_includes_exact_question_and_literals():
    assert review_fingerprint(MESSAGES)==review_fingerprint([dict(m) for m in MESSAGES])
    assert review_fingerprint(MESSAGES)!=review_fingerprint([MESSAGES[0],{"role":"user","content":"different intent"}])


def test_physical_schema_requirements():
    req=Requirements(outputs=None,simple_metric=None,percentage_outputs=[],instructions=[],
        physical_aggregates=[{"table":"widgets","operation":"count","output_index":0}],
        physical_grouping={"dimensions":[{"table":"parts","column":"kind"}]})
    assert required_physical_tables(req)=={"widgets","parts"}


def test_engine_repeated_rejected_candidate_is_not_reviewed_or_executed_again(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.core.config import get_settings
    calls=[]
    class Gateway:
        def chat(self,*,task,messages,**kwargs):
            calls.append(task)
            if task=="planning" and "Independently extract" in messages[0]["content"]:
                return response({"outputs":None,"simple_metric":None,"percentage_outputs":[],"instructions":["List role codes"]})
            if task=="planning":
                return response({"tables":["roles"]})
            if task=="sql":
                return response({"plan":{"intent":"list","tables":["roles"],"expected_columns":["role_code"]},
                    "sql":"SELECT role_code FROM roles"})
            return response({"accepted":False,"reason":"Fixture rejection"})
    def forbidden(sql):
        pytest.fail("A rejected candidate must never execute")
    monkeypatch.setattr(engine,"execute_sql",forbidden)
    settings=get_settings().model_copy(update={"sql_symbolic_enabled":False,"sql_independent_planning_enabled":False,"sql_joint_planning_enabled":False})
    out=engine.TextToSQLEngine(settings=settings,gateway=Gateway()).ask("List role codes",role=Role.admin)
    assert out.status=="error"
    assert calls.count("verification")==1
    assert calls.count("planning")==2
    assert out.verification["duplicate_negative_review_calls_avoided"]==1
    assert out.verification["duplicate_candidate_stopped"] is True
    assert calls.count("sql")==2
    assert out.verification["llm_task_usage"]["verification"]["calls"]==1


def test_plan_tables_are_advisory_after_sql_validation(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.core.config import get_settings
    from types import SimpleNamespace
    executed=[]
    class Gateway:
        def chat(self,*,task,messages,**kwargs):
            if task=="planning" and "Independently extract" in messages[0]["content"]:
                return response({"outputs":["role_code"],"simple_metric":None,"percentage_outputs":[],"instructions":["List role codes"]})
            if task=="planning":
                return response({"tables":["roles"]})
            if task=="sql":
                return response({"plan":{"intent":"list","tables":["users"],"expected_columns":["role_code"]},
                    "sql":"SELECT role_code FROM roles"})
            return response({"accepted":True,"reason":"Matches the original intent"})
    def execute(sql):
        executed.append(sql)
        return SimpleNamespace(rows=[{"role_code":"guard"}],columns=["role_code"],truncated=False,row_count=1)
    monkeypatch.setattr(engine,"execute_sql",execute)
    settings=get_settings().model_copy(update={"sql_symbolic_enabled":False,"sql_independent_planning_enabled":False,"sql_joint_planning_enabled":False})
    out=engine.TextToSQLEngine(settings=settings,gateway=Gateway()).ask("List role codes",role=Role.admin)
    assert out.status=="ok"
    assert out.plan["tables"]==["roles"]
    assert len(executed)==1
    assert out.candidate_diagnostics[0]["plan_tables_reconciled"] is True
