"""Offline compiler and independent business-rule regression tests."""
from types import SimpleNamespace
import json

import pytest
from app.database.models import Role
from app.schema_catalog.service import load_catalog
from app.text_to_sql.symbolic import compile_contract, compile_confirmed_metric, UnsupportedContract
from app.text_to_sql.validator import validate_sql
from app.text_to_sql.correctness import semantic_count_errors


def view(role=Role.admin):
    catalog = load_catalog()
    return catalog, catalog.filtered_schema(role, catalog.table_names())


def compile_checked(contract):
    catalog, schema = view()
    result = compile_contract(contract, catalog, schema)
    valid = validate_sql(result.sql, Role.admin, catalog)
    assert valid.ok, valid.errors
    return result.sql


def column(name, step=0):
    return {"name": name, "step": step}


def pred(name, value, step=0):
    return {"column": column(name, step), "operator": "eq", "value": value}


def field(name):
    return {"alias": name, "operation": "column", "column": column(name)}


def step(table, side, keys, person=None):
    return {"table": table, "foreign_key_side": side, "foreign_key_columns": keys, "person": person}


def test_confirmed_metrics_compile_without_extra_filters():
    catalog, schema = view()
    for metric in ("active_guard_count", "active_employee_count", "deployed_guard_count"):
        result = compile_confirmed_metric(metric, catalog, schema)
        assert not semantic_count_errors(metric, result.sql)
        assert validate_sql(result.sql, Role.admin, catalog).ok
    assert "shift_assignments" not in compile_confirmed_metric("active_guard_count", catalog, schema).sql


def test_annual_leave_balance_is_independent_and_preserves_root():
    sql = compile_checked({
        "root": "users", "person": {"kind": "guard", "employment": "employed"},
        "mode": "root_rows", "outputs": [field("user_id"), field("name"), {
            "alias": "balance", "operation": "sum", "column": column("balance_days", 1),
            "zero_if_empty": True, "relation": {
                "steps": [step("leave_balances", "next", ["user_id"]),
                          step("leave_types", "previous", ["leave_type_id"])],
                "filters": [pred("year", 2026, 1), pred("code", "annual", 2)]
            }}]})
    assert "p2.code = 'annual'" in sql and "p1.year = 2026" in sql
    assert "COALESCE((SELECT SUM(p1.balance_days)" in sql
    assert "r.role_id = 3" in sql and "r.status = 1" in sql


def test_guard_attendance_count_uses_eligible_entity_key():
    sql = compile_checked({
        "root": "shifts", "mode": "root_rows", "outputs": [field("shift_id"), field("name"), {
            "alias": "attendance_count", "operation": "count", "column": column("attendance_record_id", 1),
            "relation": {"steps": [step("attendance_records", "next", ["shift_id"])]}}, {
            "alias": "guard_count", "operation": "count", "column": column("user_id", 2), "distinct": True,
            "relation": {"steps": [step("attendance_records", "next", ["shift_id"]),
                                   step("users", "previous", ["user_id"], {"kind": "guard"})]}
        }]})
    assert "COUNT(DISTINCT p2.user_id)" in sql and "p2.role_id = 3" in sql
    assert sql.count("SELECT COUNT") == 2


def test_customer_population_preserved_without_extra_site_status():
    sql = compile_checked({
        "root": "customers", "mode": "root_rows", "filters": [pred("status", 1)],
        "outputs": [field("customer_id"), field("name"), {
            "alias": "site_count", "operation": "count", "column": column("site_id", 1), "distinct": True,
            "relation": {"steps": [step("sites", "next", ["customer_id"]), step("shifts", "next", ["site_id"])],
                         "filters": [pred("status", 1, 2), pred("publish_status", "published", 2)]}
        }]})
    assert "FROM customers r WHERE r.status = 1" in sql
    assert "p1.status" not in sql
    assert "COUNT(DISTINCT p1.site_id)" in sql


def test_absence_test_applies_guard_and_employment_inside_subquery():
    sql = compile_checked({
        "root": "shifts", "mode": "root_rows", "outputs": [field("shift_id"), field("name")],
        "existence": [{"relation": {"steps": [step("shift_assignments", "next", ["shift_id"])]}},
                      {"negated": True, "relation": {
                        "steps": [step("shift_assignments", "next", ["shift_id"]),
                                  step("users", "previous", ["user_id"], {"kind": "guard", "employment": "employed"})],
                        "filters": [pred("status", "deployed", 1)]}}]})
    assert "NOT EXISTS" in sql and "p2.role_id = 3" in sql and "p2.status = 1" in sql


def test_denied_column_and_unapproved_relationship_fail():
    catalog, schema = view()
    with pytest.raises(UnsupportedContract):
        compile_contract({"root": "users", "mode": "root_rows", "outputs": [field("password")]}, catalog, schema)
    with pytest.raises(UnsupportedContract):
        compile_contract({"root": "users", "mode": "root_rows", "outputs": [field("name"), {
            "alias": "n", "operation": "count", "relation": {"steps": [step("customers", "next", ["user_id"])]}
        }]}, catalog, schema)
    catalog, schema = view(Role.guard)
    with pytest.raises(UnsupportedContract):
        compile_contract({"root": "users", "mode": "root_rows", "outputs": [field("name")]}, catalog, schema)


def test_compiler_rejects_fanout_of_parent_measure():
    catalog, schema = view()
    with pytest.raises(UnsupportedContract):
        compile_contract({"root": "customers", "mode": "root_rows", "outputs": [{
            "alias": "total", "operation": "sum", "column": column("charge_rate_per_hour", 1),
            "relation": {"steps": [step("sites", "next", ["customer_id"]), step("shifts", "next", ["site_id"])]}
        }]}, catalog, schema)


def test_literal_injection_is_not_executable_sql():
    sql = compile_checked({"root": "users", "mode": "root_rows", "outputs": [field("name")],
                           "filters": [pred("name", "x' OR 1=1 --")]})
    import sqlglot
    tree = sqlglot.parse_one(sql, read="mysql")
    from sqlglot import exp
    assert not list(tree.find_all(exp.Or))
    assert len(list(tree.find_all(exp.Select))) == 1
