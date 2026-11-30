"""Audit-log service (application PostgreSQL `audit_log` table).

Audit details must never contain secrets, password hashes, tokens or
sensitive business values — only actor, action, target and safe metadata.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.models import AuditLog

log = get_logger("audit")


def write_audit(
    session: Session,
    *,
    actor: str,
    action: str,
    target: str | None = None,
    detail: dict | None = None,
) -> AuditLog:
    row = AuditLog(actor=actor, action=action, target=target, detail_json=detail or {})
    session.add(row)
    session.commit()
    session.refresh(row)
    log.info("audit actor=%s action=%s target=%s", actor, action, target)
    return row
