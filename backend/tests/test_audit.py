"""Audit rows are written for denied permission checks and failed logins."""
from __future__ import annotations

import uuid

from sqlalchemy import desc

from app.auth.service import authorize_access
from app.database.models import AuditLog, Role


def test_denied_permission_check_writes_audit(db_session):
    actor = f"audit-test-{uuid.uuid4().hex[:8]}@example.invalid"
    decision = authorize_access(
        db_session,
        actor=actor,
        role=Role.guard,
        table="users",
        columns=["passport_number"],
    )
    assert not decision.allowed
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.actor == actor, AuditLog.action == "permission_denied")
        .order_by(desc(AuditLog.id))
        .first()
    )
    assert row is not None
    assert row.target == "users"
    assert row.detail_json["role"] == "guard"


def test_allowed_check_writes_no_denial_audit(db_session):
    actor = f"audit-ok-{uuid.uuid4().hex[:8]}@example.invalid"
    decision = authorize_access(
        db_session, actor=actor, role=Role.dispatcher, table="shifts", columns=["name"]
    )
    assert decision.allowed
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.actor == actor, AuditLog.action == "permission_denied")
        .first()
    )
    assert row is None


def test_failed_login_writes_audit(client, db_session, admin_credentials):
    resp = client.post(
        "/api/auth/login",
        json={"email": admin_credentials["email"], "password": "wrong-again"},
    )
    assert resp.status_code == 401
    row = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.actor == admin_credentials["email"],
            AuditLog.action == "login_failure",
        )
        .order_by(desc(AuditLog.id))
        .first()
    )
    assert row is not None
