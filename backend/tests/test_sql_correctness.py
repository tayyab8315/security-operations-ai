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

def test_parent_measure_fanout_rejected():
    bad = ("SELECT SUM(s.required_headcount) AS n FROM shifts s "
           "JOIN shift_assignments sa ON s.shift_id = sa.shift_id")
    good = ("SELECT SUM(s.required_headcount) AS n FROM shifts s "
            "WHERE EXISTS (SELECT 1 FROM shift_assignments sa WHERE sa.shift_id = s.shift_id)")
    assert not validate_sql(bad, Role.admin).ok
    assert validate_sql(good, Role.admin).ok


def test_filtered_measure_lookup_requires_governing_predicate():
    from sqlglot import parse_one
    from app.schema_catalog.service import load_catalog
    from app.text_to_sql.correctness import filtered_measure_errors
    sql = ("SELECT u.user_id,SUM(b.balance_days) FROM users u "
           "LEFT JOIN leave_balances b ON b.user_id=u.user_id "
           "LEFT JOIN leave_types t ON t.leave_type_id=b.leave_type_id AND t.code='annual' "
           "GROUP BY u.user_id")
    def errors(s):
        return filtered_measure_errors(parse_one(s, read="mysql"), load_catalog())
    assert errors(sql) == ["filtered_left_join_measure_unproved"]
    assert not errors(sql.replace("SUM(b.balance_days)", "SUM(CASE WHEN t.leave_type_id IS NOT NULL THEN b.balance_days ELSE 0 END)"))
    assert not errors(sql.replace("LEFT JOIN leave_types", "JOIN leave_types"))
    assert not errors(sql.replace(" GROUP BY", " WHERE t.leave_type_id IS NOT NULL GROUP BY"))
