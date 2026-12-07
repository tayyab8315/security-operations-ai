"""SQL validator unit tests (spec §5.8) — no LLM, no network.

Every rejection case must fail closed: ok is False and at least one error
is reported.
"""
from __future__ import annotations

import pytest

from app.database.models import Role
from app.text_to_sql.validator import validate_sql


def test_valid_simple_select_passes():
    r = validate_sql("SELECT COUNT(*) AS n FROM users WHERE status = 1", Role.admin)
    assert r.ok, r.errors
    assert r.tables == ["users"]


def test_valid_join_passes():
    r = validate_sql(
        "SELECT c.name FROM sites s JOIN customers c ON c.customer_id = s.customer_id",
        Role.dispatcher,
    )
    assert r.ok, r.errors


def test_valid_cte_passes():
    r = validate_sql(
        "WITH g AS (SELECT user_id FROM users WHERE role_id = 3) "
        "SELECT COUNT(*) FROM g JOIN users u ON u.user_id = g.user_id",
        Role.admin,
    )
    assert r.ok, r.errors


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO users (name) VALUES ('x')",
        "UPDATE users SET status = 0 WHERE user_id = 1",
        "DELETE FROM users WHERE user_id = 1",
        "DROP TABLE users",
        "ALTER TABLE users ADD COLUMN x INT",
        "TRUNCATE TABLE users",
        "SELECT 1; SELECT 2",
        "SELECT 1; DELETE FROM users",
        "WITH x AS (DELETE FROM users RETURNING user_id) SELECT * FROM x",
    ],
)
def test_writes_and_multi_statement_rejected(sql: str):
    r = validate_sql(sql, Role.admin)
    assert not r.ok, f"should reject: {sql}"


def test_select_into_rejected():
    r = validate_sql("SELECT name FROM sites INTO OUTFILE '/tmp/out.txt'", Role.admin)
    assert not r.ok


def test_unknown_table_rejected():
    r = validate_sql("SELECT name FROM no_such_table", Role.admin)
    assert not r.ok
    assert any("unknown table" in e for e in r.errors)


def test_unknown_table_with_wildcard_is_also_rejected():
    r = validate_sql("SELECT * FROM no_such_table", Role.admin)
    assert not r.ok
    assert any("wildcards are forbidden" in e for e in r.errors)


def test_unknown_column_rejected():
    r = validate_sql("SELECT no_such_column FROM users", Role.admin)
    assert not r.ok
    assert any("unknown column" in e for e in r.errors)


def test_hard_denied_password_rejected_for_admin_too():
    r = validate_sql("SELECT password FROM users WHERE user_id = 1", Role.admin)
    assert not r.ok
    assert any("denied for all roles" in e for e in r.errors)


def test_hard_denied_token_rejected_for_admin_too():
    r = validate_sql("SELECT token_hash FROM password_reset_tokens", Role.admin)
    assert not r.ok


def test_sensitive_column_rejected_for_guard_allowed_for_admin():
    # users.passport_number is flagged sensitive in the catalog.
    sql = "SELECT passport_number FROM users WHERE user_id = 3"
    assert not validate_sql(sql, Role.guard).ok
    assert validate_sql(sql, Role.admin).ok


def test_table_outside_role_group_rejected():
    # guards may not read invoice tables at all
    r = validate_sql("SELECT total_amount FROM invoice_runs", Role.guard)
    assert not r.ok


def test_denied_function_rejected():
    r = validate_sql("SELECT LOAD_FILE('/etc/passwd')", Role.admin)
    assert not r.ok


def test_limit_over_max_rejected():
    r = validate_sql("SELECT name FROM sites LIMIT 5000", Role.admin)
    assert not r.ok


def test_unparseable_sql_fails_closed():
    r = validate_sql("SELEC FROM WHERE )(", Role.admin)
    assert not r.ok


@pytest.mark.parametrize("sql", [
    "SELECT * FROM users",
    "SELECT u.* FROM users u",
    "WITH x AS (SELECT * FROM users) SELECT COUNT(*) FROM x",
    "SELECT u.name FROM other_database.users u",
    "SELECT missing.name FROM users u",
    "SELECT name FROM users u JOIN sites s ON 1 = 1",
])
def test_unsafe_or_ambiguous_projection_rejected(sql):
    assert not validate_sql(sql, Role.admin).ok


def test_guard_scope_requires_mandatory_filter_for_every_alias():
    from app.text_to_sql.engine import TextToSQLEngine
    engine = TextToSQLEngine.__new__(TextToSQLEngine)
    check = engine._guard_scope_ok
    assert check("SELECT user_id FROM attendance_records WHERE user_id = 7",
                 7, ["attendance_records"])
    assert not check("SELECT user_id FROM attendance_records WHERE user_id = 7 OR 1 = 1",
                     7, ["attendance_records"])
    assert not check("SELECT user_id FROM attendance_records WHERE NOT user_id = 7",
                     7, ["attendance_records"])
    assert not check("SELECT a.user_id FROM attendance_records a JOIN leave_requests l "
                     "ON 1 = 1 WHERE a.user_id = 7", 7,
                     ["attendance_records", "leave_requests"])
    assert check("SELECT a.user_id FROM attendance_records a JOIN leave_requests l "
                 "ON a.user_id = l.user_id WHERE a.user_id = 7 AND l.user_id = 7",
                 7, ["attendance_records", "leave_requests"])


@pytest.mark.parametrize("sql", [
    "SELECT user_id FROM users /*! WHERE status=1 */",
    "SELECT user_id FROM users /*M! WHERE status=1 */",
    "SELECT /*+ SET_VAR(max_execution_time=999999) */ user_id FROM users",
    "SELECT @value FROM users",
    "SELECT @@version FROM users",
    "SELECT @value := user_id FROM users",
    "SELECT user_id FROM users FOR UPDATE",
    "SELECT user_id FROM users LOCK IN SHARE MODE",
    "SELECT LAST_INSERT_ID(user_id) FROM users",
    "SELECT RELEASE_ALL_LOCKS() FROM users",
])
def test_execution_parser_boundary_and_session_operations_rejected(sql):
    assert not validate_sql(sql,Role.admin).ok


def test_ordinary_comments_and_named_columns_remain_supported():
    assert validate_sql("SELECT /* explanation */ user_id FROM users",Role.admin).ok
