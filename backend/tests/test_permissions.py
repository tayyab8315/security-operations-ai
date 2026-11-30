"""Permission matrix: RBAC table groups + catalog-driven column rules."""
from __future__ import annotations

from app.auth.permissions import (
    check_column_access,
    check_table_access,
    filter_allowed_columns,
)
from app.database.models import Role


def test_admin_can_read_operational_table():
    assert check_table_access(Role.admin, "users").allowed
    assert check_table_access(Role.admin, "payroll_lines").allowed


def test_credential_columns_denied_for_everyone_including_admin():
    for role in Role:
        assert not check_column_access(role, "users", "password").allowed
        assert not check_column_access(role, "password_reset_tokens", "token_hash").allowed
        assert not check_column_access(role, "accounting_connections", "access_token_enc").allowed
        assert not check_column_access(role, "customers", "portal_password").allowed


def test_sensitive_columns_admin_only():
    # passport_number is catalog-flagged sensitive (passport / national ID).
    assert check_column_access(Role.admin, "users", "passport_number").allowed
    for role in (Role.dispatcher, Role.guard, Role.client):
        assert not check_column_access(role, "users", "passport_number").allowed


def test_role_table_groups():
    assert check_table_access(Role.dispatcher, "shift_assignments").allowed
    assert not check_table_access(Role.dispatcher, "payroll_lines").allowed
    assert check_table_access(Role.guard, "shifts").allowed
    assert not check_table_access(Role.guard, "users").allowed
    assert check_table_access(Role.client, "sites").allowed
    assert not check_table_access(Role.client, "payroll_runs").allowed
    assert not check_table_access(Role.client, "bank_accounts").allowed


def test_unknown_table_denied_for_all_roles():
    for role in Role:
        assert not check_table_access(role, "no_such_table").allowed


def test_filter_allowed_columns_splits():
    allowed, denied = filter_allowed_columns(
        Role.dispatcher, "users", ["name", "passport_number", "password", "email"]
    )
    assert allowed == ["name", "email"]
    assert sorted(denied) == ["passport_number", "password"]
