"""Authorization service: permission checks with audit-on-deny (spec §12)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.auth.permissions import Decision, check_column_access, check_table_access
from app.database.models import Role
from app.monitoring.audit import write_audit


def authorize_access(
    db: Session,
    *,
    actor: str,
    role: Role,
    table: str,
    columns: list[str] | None = None,
) -> Decision:
    """Check table (and optionally column) access for a role.

    Every DENIED decision is written to the audit log. Allowed decisions are
    not audited here (query execution auditing arrives with Phase 3).
    """
    decision = check_table_access(role, table)
    if decision.allowed and columns:
        for col in columns:
            decision = check_column_access(role, table, col)
            if not decision.allowed:
                break
    if not decision.allowed:
        write_audit(
            db,
            actor=actor,
            action="permission_denied",
            target=table,
            detail={"role": role.value, "columns": columns or [], "reason": decision.reason},
        )
    return decision
