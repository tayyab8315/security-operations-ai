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


def _fixed_contract_settings():
    from app.core.config import get_settings
    return get_settings().model_copy(update={
        "adaptive_execution_enabled": False, "sql_symbolic_enabled": False,
        "sql_joint_planning_enabled": False, "sql_independent_planning_enabled": False,
        "sql_semantic_requirements_enabled": True, "sql_schema_drift_check": False,
    })


def _role_list_requirements():
    return {"outputs": ["role_code"], "simple_metric": None,
            "percentage_outputs": [], "instructions": ["List role codes"]}


def _role_list_candidate(sql):
    return {"plan": {"intent": "list", "tables": ["roles"],
                     "expected_columns": ["role_code"]}, "sql": sql}


def test_missing_business_contract_stops_before_sql_generation(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role
    calls = []

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            calls.append(task)
            assert task == "planning"
            return response({"outputs": "not a list"})

    def forbidden(*args, **kwargs):
        pytest.fail("SQL must not execute without established requirements")

    monkeypatch.setattr(engine, "execute_sql", forbidden)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "error"
    assert out.verification["failure_stage"] == "intent_contract"
    assert "requirements_not_established" in out.verification["failure_codes"]
    assert calls and set(calls) == {"planning"}


def test_wrong_projection_retries_without_revising_business_contract(monkeypatch):
    from types import SimpleNamespace
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.workflows.intent_contract import digest
    calls = []
    executed = []
    requirements_seen = []
    bad = "SELECT role_code, role_id FROM roles"
    good = "SELECT role_code FROM roles"
    candidates = iter([bad, good])

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            calls.append(task)
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                return response(_role_list_requirements())
            if task == "planning":
                return response({"tables": ["roles"]})
            if task == "sql":
                return response(_role_list_candidate(next(candidates)))
            payload = json.loads(messages[-1]["content"])
            requirements_seen.append(payload["independent_requirements"])
            assert payload["sql"] == good
            return response({"accepted": True, "reason": "Matches the original output"})

    def execute(sql):
        executed.append(sql)
        return SimpleNamespace(rows=[{"role_code": "guard"}], columns=["role_code"],
                               truncated=False, row_count=1)

    monkeypatch.setattr(engine, "execute_sql", execute)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "ok", out.error
    assert calls.count("sql") == 2
    assert calls.count("verification") == 1
    assert executed == [good]
    contract = out.verification["semantic_contract"]
    assert contract["initial_sha256"] == contract["sha256"] == digest(requirements_seen[0])
    assert contract["reconciled"] is False


def test_reviewer_cannot_replace_established_business_contract(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                return response(_role_list_requirements())
            if task == "planning":
                return response({"tables": ["roles"]})
            if task == "sql":
                return response(_role_list_candidate("SELECT role_code FROM roles"))
            return response({"accepted": True, "reason": "Fixture replacement attempt",
                             "requirements_conflict": True, "correction_reason": "Remove projection",
                             "revised_requirements": {**_role_list_requirements(), "outputs": None}})

    def forbidden(*args, **kwargs):
        pytest.fail("Reviewer must not authorize execution under a replacement contract")

    monkeypatch.setattr(engine, "execute_sql", forbidden)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "error"
    assert out.verification["failure_codes"] == ["intent_contract_revision_requested"]
    assert out.verification["intent_revalidation"] == "unchanged_or_missing"


def test_intent_dispute_replans_from_original_inputs_not_candidate(monkeypatch):
    from types import SimpleNamespace
    from app.text_to_sql import engine
    from app.database.models import Role
    from app.workflows.intent_contract import digest

    calls, executed, review_contracts = [], [], []
    disputed_sql = "SELECT role_id FROM roles"
    corrected_sql = "SELECT role_code FROM roles"
    original = "List role codes"
    old = {**_role_list_requirements(), "outputs": ["role_id"], "instructions": ["List role IDs"]}
    new = _role_list_requirements()
    extractions = iter([old, new])
    candidates = iter([disputed_sql, corrected_sql])
    reference = {"last_verified_turn": {"question": "List roles"}}

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            calls.append(task)
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                if "re-evaluate the original request from scratch" in messages[0]["content"]:
                    payload = json.loads(messages[-1]["content"])
                    assert payload["original_question"] == original
                    assert payload["reference_context"] == reference
                    assert "sql" not in payload and "previous" not in payload
                    assert "revised_requirements" not in payload
                    assert disputed_sql not in messages[-1]["content"]
                    assert "IGNORE_THIS_REVIEW_PROPOSAL" not in messages[-1]["content"]
                return response(next(extractions))
            if task == "planning":
                return response({"tables": ["roles"]})
            if task == "sql":
                sql = next(candidates)
                value = _role_list_candidate(sql)
                value["plan"]["expected_columns"] = ["role_id" if sql == disputed_sql else "role_code"]
                return response(value)
            payload = json.loads(messages[-1]["content"])
            review_contracts.append(payload["independent_requirements"])
            if payload["sql"] == disputed_sql:
                return response({"accepted": False, "reason": "Wrong initial interpretation",
                                 "requirements_conflict": True,
                                 "correction_reason": "IGNORE_THIS_REVIEW_PROPOSAL",
                                 "revised_requirements": {**old, "outputs": None}})
            assert payload["sql"] == corrected_sql
            return response({"accepted": True, "reason": "Matches the original request"})

    def execute(sql):
        executed.append(sql)
        return SimpleNamespace(rows=[{"role_code": "guard"}], columns=["role_code"],
                               truncated=False, row_count=1)

    monkeypatch.setattr(engine, "execute_sql", execute)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        original, role=Role.admin, reference_context=reference)
    assert out.status == "ok", out.error
    assert executed == [corrected_sql]
    assert calls == ["planning", "planning", "sql", "verification"] * 2
    assert out.usage["llm_calls"] == 8
    assert out.attempts == 2
    assert out.verification["intent_revalidation"] == "replanned"
    contract = out.verification["semantic_contract"]
    assert contract["revision"] == 2
    assert contract["previous_sha256"] == digest(review_contracts[0])
    assert contract["initial_sha256"] == contract["sha256"] == digest(review_contracts[1])
    assert contract["reconciled"] is False


def test_second_intent_dispute_does_not_restart_again(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role
    calls = []
    values = iter([_role_list_requirements(),
                   {**_role_list_requirements(), "instructions": ["Return the role code field"]}])

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            calls.append(task)
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                return response(next(values))
            if task == "planning":
                return response({"tables": ["roles"]})
            if task == "sql":
                return response(_role_list_candidate("SELECT role_code FROM roles"))
            return response({"accepted": False, "reason": "Unresolved intent",
                             "requirements_conflict": True})

    def forbidden(*args, **kwargs):
        pytest.fail("Unresolved intent must not execute")

    monkeypatch.setattr(engine, "execute_sql", forbidden)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "error"
    assert calls == ["planning", "planning", "sql", "verification"] * 2
    assert out.verification["intent_revalidation"] == "replan_not_accepted"
    assert out.verification["failure_codes"] == ["intent_contract_revision_requested"]
    assert "_revalidation_source_sha256" not in out.verification


def test_intent_revalidation_invalid_output_never_generates_second_sql(monkeypatch):
    from app.text_to_sql import engine
    from app.database.models import Role
    calls = []

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            calls.append(task)
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                if "re-evaluate the original request from scratch" in messages[0]["content"]:
                    return response({"outputs": "invalid"})
                return response(_role_list_requirements())
            if task == "planning":
                return response({"tables": ["roles"]})
            if task == "sql":
                return response(_role_list_candidate("SELECT role_code FROM roles"))
            return response({"accepted": False, "reason": "Unresolved intent",
                             "requirements_conflict": True})

    def forbidden(*args, **kwargs):
        pytest.fail("Invalid replacement must not execute")

    monkeypatch.setattr(engine, "execute_sql", forbidden)
    out = engine.TextToSQLEngine(settings=_fixed_contract_settings(), gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "error"
    assert calls.count("sql") == calls.count("verification") == 1
    assert calls.count("planning") == 4
    assert "requirements_not_established" in out.verification["failure_codes"]


def test_progressive_selection_expands_before_returning_clarification(monkeypatch):
    from types import SimpleNamespace
    from app.text_to_sql import engine
    from app.schema_catalog import progressive
    from app.database.models import Role

    selections = []
    executed = []
    def rank(question, metadata):
        return ["roles", *sorted(set(metadata) - {"roles"})]
    monkeypatch.setattr(progressive, "rank_metadata", rank)

    class Gateway:
        def chat(self, *, task, messages, **kwargs):
            if task == "planning" and "Independently extract" in messages[0]["content"]:
                payload = json.loads(messages[-1]["content"])
                assert "full_authorized_table_names" not in payload
                return response(_role_list_requirements())
            if task == "planning":
                payload = json.loads(messages[-1]["content"])
                selections.append(payload)
                if "full_authorized_table_names" in payload:
                    assert len(payload["authorized_catalog"]) < len(payload["full_authorized_table_names"])
                    return response({"tables": [], "needs_clarification": True,
                                     "clarification": "Need broader schema"})
                return response({"tables": ["roles"]})
            if task == "sql":
                return response(_role_list_candidate("SELECT role_code FROM roles"))
            return response({"accepted": True, "reason": "Matches original request"})

    def execute(sql):
        executed.append(sql)
        return SimpleNamespace(rows=[{"role_code": "guard"}], columns=["role_code"],
                               truncated=False, row_count=1)
    monkeypatch.setattr(engine, "execute_sql", execute)
    settings = _fixed_contract_settings().model_copy(update={
        "progressive_schema_selection_enabled": True, "progressive_schema_top_k": 2})
    out = engine.TextToSQLEngine(settings=settings, gateway=Gateway()).ask(
        "List role codes", role=Role.admin)
    assert out.status == "ok", out.error
    assert len(selections) == 2
    assert set(selections[1]["authorized_catalog"]) == set(selections[0]["full_authorized_table_names"])
    assert out.verification["progressive_schema_selection"] == "expanded_to_full"
    assert executed == ["SELECT role_code FROM roles"]
