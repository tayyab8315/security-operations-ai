"""Admin-only, bounded one-case execution through the real chat path."""
from __future__ import annotations

from threading import Lock
from app.evaluation.compare_runs import reference_hash
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.chat import ChatRequest, chat
from app.auth.deps import CurrentUser, require_role
from app.database.models import Role
from app.database.session import get_db
from app.core.logging import get_logger
from app.evaluation.benchmark import cases, grade, reference, comparison_dimensions

router = APIRouter(prefix="/api/benchmark", tags=["benchmark"])
admin = require_role(Role.admin)
log = get_logger("evaluation.benchmark")
_run_lock = Lock()


@router.get("/cases")
def list_cases(user: CurrentUser = Depends(admin)):
    return {"cases": [{**{key: value for key, value in case.items() if key != "reference_sql"},
                       "reference_sha256": reference_hash(case["reference_sql"])}
                      for case in cases().values()]}


@router.post("/cases/{case_id}/run")
def run_case(case_id: str, user: CurrentUser = Depends(admin), db: Session = Depends(get_db)):
    case = cases().get(case_id)
    if case is None:
        raise HTTPException(404, "Unknown benchmark case")
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "Another benchmark case is running")
    start = perf_counter()
    try:
        try:
            expected = reference(case)
        except Exception as exc:
            log.warning("benchmark_reference_error case=%s type=%s", case_id, type(exc).__name__)
            return {"id": case_id, "status": "reference_error", "reason": "Independent reference could not execute.",
                    "elapsed_ms": round((perf_counter()-start)*1000)}
        try:
            # Same API function, auth identity, conversation persistence,
            # LangGraph supervisor, SQL execution and response generation.
            # Every case starts a new conversation to prevent contamination.
            actual = chat(ChatRequest(message=case["question"]), user=user, db=db)
        except Exception as exc:
            db.rollback()
            log.warning("benchmark_chat_error case=%s type=%s", case_id, type(exc).__name__)
            return {"id": case_id, "status": "failed", "reason": "Chat request raised a technical error.",
                    "elapsed_ms": round((perf_counter()-start)*1000)}
        try:
            after = reference(case)
            status, reason = grade(expected, actual, after)
        except Exception as exc:
            log.warning("benchmark_grade_error case=%s type=%s", case_id, type(exc).__name__)
            status, reason = "reference_error", "Reference recheck or comparison failed."
        return {"id": case_id, "status": status, "reason": reason,
                "elapsed_ms": round((perf_counter()-start)*1000),
                "expected": expected.rows, "actual": actual.get("data") or [],
                "answer": actual.get("answer"), "route": actual.get("route"),
                "language": actual.get("language"), "resolved_question": actual.get("resolved_question"),
                "reference_sql": case["reference_sql"], "generated_sql": actual.get("sql"),
                "usage": actual.get("usage"), "verification": actual.get("verification"),
                "query_details": actual.get("query_details"),
                "candidate_diagnostics": actual.get("candidate_diagnostics", []),
                "dimensions": comparison_dimensions(expected, actual) if status not in ("data_changed", "reference_error") else None,
                "conversation_id": actual.get("conversation_id")}
    finally:
        _run_lock.release()
