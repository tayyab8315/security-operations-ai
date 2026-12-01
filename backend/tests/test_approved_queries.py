"""Targeted adversarial fixtures, not held-out accuracy measurement."""
import sqlite3
import pytest
from app.database.models import Role
from app.semantic_layer.approved_queries import QUERIES, find_approved
from app.text_to_sql.validator import validate_sql


@pytest.fixture
def conn():
    db = sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE users(user_id INT, name TEXT, role_id INT, status INT);
    CREATE TABLE customers(customer_id INT, name TEXT);
    CREATE TABLE sites(site_id INT, customer_id INT, name TEXT);
    CREATE TABLE shifts(shift_id INT, site_id INT, name TEXT, shift_code TEXT);
    CREATE TABLE shift_assignments(shift_id INT, user_id INT, status TEXT);
    INSERT INTO users VALUES (1,'active',3,1),(2,'departed',3,0),
      (3,'manager',2,1),(4,'unassigned',3,1);
    INSERT INTO customers VALUES (1,'customer'),(2,'empty customer');
    INSERT INTO sites VALUES (1,1,'site'),(2,1,'empty site');
    INSERT INTO shifts VALUES (1,1,'mixed','a'),(2,1,'manager only','b'),
      (3,1,'empty','c'),(4,1,'departed only','d');
    INSERT INTO shift_assignments VALUES (1,1,'deployed'),(1,2,'deployed'),
      (2,3,'deployed'),(4,2,'deployed');
    """)
    yield db
    db.close()


def rows(conn, key):
    return conn.execute(next(q.sql for q in QUERIES if q.key == key)).fetchall()


@pytest.mark.parametrize("item", QUERIES, ids=lambda item: item.key)
def test_templates_pass_catalog(item):
    result = validate_sql(item.sql, Role.admin)
    assert result.ok, result.errors
    assert set(result.tables) == set(item.tables)


def test_counts_and_missing_guard(conn):
    assert rows(conn, "active_guards") == [(2,)]
    assert rows(conn, "deployed_guard_count") == [(1,)]
    assert set(rows(conn, "unassigned_shifts")) == {("manager only", "b"), ("empty", "c")}


def test_outer_join_preserves_guards(conn):
    result = rows(conn, "all_guard_assignments")
    assert ("unassigned", None, None, None) in result
    assert not any(r[0] == "manager" for r in result)


def test_outer_join_preserves_parents_and_filters(conn):
    result = rows(conn, "all_customer_deployments")
    assert ("empty customer", None, None, None) in result
    assert ("customer", "empty site", None, None) in result
    assert ("customer", "site", "manager only", None) in result
    assert ("customer", "site", "departed only", None) in result
    assert ("customer", "site", "mixed", "active") in result
    assert not any(r[-1] in ("manager", "departed") for r in result)


def test_extra_conditions_do_not_match_template():
    assert find_approved("How many active guards are there?") is not None
    assert find_approved("How many active guards are there in London?") is None



def test_reference_queries_match_fixture(conn):
    from collections import Counter
    from app.semantic_layer.approved_queries import REFERENCE_SQL
    for key, sql in REFERENCE_SQL.items():
        validation = validate_sql(sql, Role.admin)
        assert validation.ok, validation.errors
        assert Counter(conn.execute(sql).fetchall()) == Counter(rows(conn, key))
