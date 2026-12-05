from app.auth.row_policy import row_scope_ok, scope_columns
from app.company.registry import get_company_profile
from app.database.models import Role


def test_existing_guard_policy_preserved():
    p = scope_columns(get_company_profile(), Role.guard)
    assert p == {t:"user_id" for t in ("attendance_records","leave_requests","leave_balances","shift_assignments")}
    assert not scope_columns(get_company_profile(), Role.admin)


def test_generic_row_identity_for_different_tables():
    policy = {"orders":"owner_id","receipts":"account_id"}
    good = ("SELECT o.order_id FROM orders o JOIN receipts r ON o.order_id=r.order_id "
            "WHERE o.owner_id=42 AND r.account_id=42")
    assert row_scope_ok(good,42,["orders","receipts"],policy)
    assert not row_scope_ok(good.replace(" AND r.account_id=42",""),42,["orders","receipts"],policy)
    assert not row_scope_ok(good.replace(" AND r.account_id=42"," OR r.account_id=42"),42,["orders","receipts"],policy)
    assert not row_scope_ok(good,43,["orders","receipts"],policy)
    assert not row_scope_ok(good,None,["orders","receipts"],policy)


def test_every_alias_and_nested_query_fail_closed():
    p = {"orders":"owner_id"}
    assert not row_scope_ok("SELECT a.order_id FROM orders a JOIN orders b ON a.order_id=b.order_id WHERE a.owner_id=1",1,["orders"],p)
    assert not row_scope_ok("SELECT order_id FROM orders WHERE owner_id=1 AND EXISTS(SELECT 1 FROM orders)",1,["orders"],p)
    assert not row_scope_ok("SELECT order_id FROM orders WHERE owner_id='1'",1,["orders"],p)
    assert row_scope_ok("SELECT order_id FROM orders WHERE owner_id=1",1,["orders"],p)
