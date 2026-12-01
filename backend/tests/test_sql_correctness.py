"""Offline regression tests for SQL relationship and verification changes."""
from app.database.models import Role
from app.text_to_sql.validator import validate_sql
from app.text_to_sql.correctness import confirmed_count_errors
from app.text_to_sql.engine import TextToSQLEngine
from app.text_to_sql.plan import QueryPlan
from app.execution.service import ExecutionResult


def test_fk_join_and_wrong_join():
    assert validate_sql("SELECT c.name FROM sites s JOIN customers c ON c.customer_id = s.customer_id", Role.admin).ok
    assert not validate_sql("SELECT s.name FROM sites s JOIN customers c ON c.customer_id = s.site_id", Role.admin).ok
    assert not validate_sql("SELECT s.name FROM sites s JOIN customers c ON 1 = 1", Role.admin).ok


def test_confirmed_business_filters():
    q = "How many active guards are there?"
    assert confirmed_count_errors(q, "SELECT COUNT(*) FROM users WHERE status = 1")
    assert confirmed_count_errors(q, "SELECT COUNT(*) FROM users WHERE role_id = 3 OR status = 1")
    assert not confirmed_count_errors(q, "SELECT COUNT(*) FROM users WHERE role_id = 3 AND status = 1")


def test_grouped_aggregate_and_aliases():
    engine = TextToSQLEngine.__new__(TextToSQLEngine)
    result = ExecutionResult(rows=[{"n": 2}, {"n": 3}], columns=["n"], row_count=2)
    sql = "SELECT COUNT(*) AS n FROM users GROUP BY status"
    assert engine._verify(QueryPlan(intent="aggregate", expected_columns=["n"]), sql, result)["verified"]
    assert not engine._verify(QueryPlan(intent="aggregate", expected_columns=["other"]), sql, result)["verified"]



def test_composite_key_and_parent_fanout():
    from sqlglot import parse_one
    from app.schema_catalog.service import Catalog, TableInfo, ColumnInfo
    from app.text_to_sql.correctness import join_errors, fanout_errors
    fk = [{"column": c, "referenced_table": "parent", "referenced_column": c} for c in ("a", "b")]
    catalog = Catalog(tables={
        "parent": TableInfo(name="parent", primary_key=["a", "b"]),
        "child": TableInfo(name="child", primary_key=["id"],
                           foreign_keys=fk, foreign_key_groups=[fk]),
    })
    bad = parse_one("SELECT p.a FROM parent p JOIN child c ON p.a = c.a")
    good = parse_one("SELECT p.a FROM parent p JOIN child c ON p.a = c.a AND p.b = c.b")
    fanout = parse_one("SELECT SUM(p.amount) FROM parent p JOIN child c ON p.a = c.a AND p.b = c.b")
    assert join_errors(bad, catalog)
    assert not join_errors(good, catalog)
    assert fanout_errors(fanout, catalog)


def test_metadata_drift_detection():
    from app.schema_catalog.service import Catalog, ColumnInfo, TableInfo
    from app.schema_catalog.drift import compare_metadata
    catalog = Catalog(tables={"users": TableInfo(name="users", primary_key=["id"],
                                                 columns=[ColumnInfo(name="id", type="int")])})
    keys = [("users", "PRIMARY", "id", None, None, None, 1, "test")]
    assert not compare_metadata(catalog, [("users", "id")], keys)
    assert compare_metadata(catalog, [("users", "id"), ("users", "secret_new")], keys)


def test_independent_review_strict_boolean():
    import pytest
    from app.text_to_sql.semantic_review import review_sql

    class Gateway:
        def __init__(self, output):
            self.output = output

        def chat(self, **kwargs):
            assert kwargs["task"] == "verification"
            return {"choices": [{"message": {"content": self.output}}]}

    args = dict(question="count guards", schema="TABLE users", definitions=[], plan={}, sql="SELECT COUNT(*) FROM users")
    assert review_sql(Gateway('{"supported":true}'), **args)[0]
    assert not review_sql(Gateway('{"supported":false}'), **args)[0]
    with pytest.raises(ValueError):
        review_sql(Gateway('{"supported":"true"}'), **args)
