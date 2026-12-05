"""Offline benchmark manifest, grading and authorization checks."""
from types import SimpleNamespace

from app.database.models import Role
from app.evaluation.benchmark import cases, grade, signature
from app.text_to_sql.validator import validate_sql


def test_manifest_has_100_unique_questions():
    entries = list(cases().values())
    assert len(entries) == 100
    assert len({e["question"] for e in entries}) == 100
    assert len({e["category"] for e in entries}) == 10


def test_reference_queries_parse_and_authorize():
    # A trusted reference still must use allowed read-only business columns.
    invalid = [(case["id"], validation.errors) for case in cases().values()
               if not (validation := validate_sql(case["reference_sql"], Role.admin)).ok]
    assert not invalid, invalid


def actual(rows):
    return {"route": "database", "data": rows, "sql": "SELECT 1",
            "verification": {"db_status": "ok"}, "query_details": {"verified": True}}


def test_exact_result_multiset_and_column_order():
    expected = SimpleNamespace(columns=["a", "b"], rows=[{"a": "x", "b": 1}, {"a": "x", "b": 1}])
    assert grade(expected, actual([{"name": "x", "n": 1.0}, {"name": "x", "n": 1}]))[0] == "passed"
    assert grade(expected, actual([{"name": "x", "n": 1}]))[0] == "failed"
    assert grade(expected, actual([{"n": 1, "name": "x"}, {"n": 1, "name": "x"}]))[0] == "failed"


def test_empty_and_changed_reference_are_not_passes():
    empty = SimpleNamespace(columns=["a"], rows=[])
    assert grade(empty, actual([]))[0] == "inconclusive"
    changed = SimpleNamespace(columns=["a"], rows=[{"a": 1}])
    assert grade(empty, actual([]), changed)[0] == "data_changed"


def test_non_database_route_and_unverified_sql_fail():
    ref = SimpleNamespace(columns=["a"], rows=[{"a": 1}])
    assert grade(ref, {**actual([{"a": 1}]), "route": "general"})[0] == "failed"
    assert grade(ref, {**actual([{"a": 1}]), "query_details": {}})[0] == "failed"
    assert signature([{"a": None}]) != signature([{"a": 0}])
    assert signature([{"a": "1"}]) != signature([{"a": 1}])


def test_empty_match_separates_result_and_semantic_evidence():
    from app.evaluation.benchmark import comparison_dimensions
    ref = SimpleNamespace(columns=["a"], rows=[])
    value = {**actual([]), "result_columns":["alias"]}
    assert grade(ref,value)[0]=="inconclusive"
    assert comparison_dimensions(ref,value)=={"execution":"completed","projection":"match","result":"match","semantic":"not_independently_assessed","empty_match":True}
    assert grade(ref,{**value,"result_columns":["x","y"]})[0]=="failed"


def test_technical_failure_not_counted_as_sql_mismatch():
    from app.evaluation.benchmark import comparison_dimensions
    ref = SimpleNamespace(columns=["a"],rows=[{"a":1}])
    assert comparison_dimensions(ref,{"route":"technical_error"})["result"]=="not_assessed"
