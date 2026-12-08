"""POST /api/query — natural-language database questions (spec §5.13).

JWT required. Runs the Text-to-SQL engine under the caller's role and
returns structured results: rows, the generated SQL, the validated plan,
deterministic verification and a data-derived summary. Every call —
success, denial, clarification or failure — is written to the audit log
with the SQL hash (never sensitive result values).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user
from app.database.models import Role
from app.database.session import get_db
from app.database.resources import business_tenant_scope
from app.monitoring.audit import write_audit
from app.text_to_sql.engine import TextToSQLEngine

router = APIRouter(prefix="/api", tags=["query"])


class QueryRequest(BaseModel):
    question: str
    conversation_id: str | None = None


class QueryResponse(BaseModel):
    status: str
    question: str
    answer_data: list[dict]
    columns: list[str]
    sql: str | None
    plan: dict | None
    verification: dict
    summary: str
    model: str | None
    usage: dict
    error: str | None


@router.post("/query", response_model=QueryResponse)
def query(
    payload: QueryRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QueryResponse:
    engine = TextToSQLEngine()
    with business_tenant_scope(user.tenant):
        outcome = engine.ask(
            payload.question,
            role=user.role,
            business_user_id=user.business_user_id,
        )
    write_audit(
        db,
        actor=user.email,
        action="query.ask",
        target="text_to_sql",
        detail={
            "question": payload.question[:500],
            "conversation_id": payload.conversation_id,
            "status": outcome.status,
            "sql_hash": outcome.sql_hash,
            "rows": len(outcome.rows),
            "attempts": outcome.attempts,
            "model": outcome.model,
        },
    )
    verified = outcome.status == "ok" and outcome.verification.get("verified") is True
    admin = user.role == Role.admin
    return QueryResponse(
        status="error" if outcome.status == "ok" and not verified else outcome.status,
        question=outcome.question,
        answer_data=outcome.rows if verified else [],
        columns=outcome.columns if verified else [],
        sql=outcome.sql if admin and verified else None,
        plan=outcome.plan if admin and verified else None,
        verification=outcome.verification if admin else {"verified": verified},
        summary=outcome.summary if verified else "No verified result available.",
        model=outcome.model,
        usage=outcome.usage,
        error=outcome.error if admin else None,
    )
