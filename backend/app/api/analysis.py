"""Spreadsheet analysis endpoint (Phase 4, spec §7)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.analysis.spreadsheet import SpreadsheetOperation, run_operation
from app.auth.deps import CurrentUser, get_current_user
from app.database.session import get_db
from app.monitoring.audit import write_audit

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.post("/spreadsheet")
async def spreadsheet_analysis(
    file: UploadFile = File(...),
    operation: str = Form(...),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    data = await file.read()
    try:
        op = SpreadsheetOperation.model_validate(json.loads(operation))
    except Exception as exc:  # noqa: BLE001
        from app.analysis.spreadsheet import AnalysisError

        raise AnalysisError(f"Invalid operation JSON: {exc}") from exc
    result = run_operation(data, file.filename or "upload", op)
    write_audit(db, actor=user.email, action="analysis.spreadsheet",
                target=file.filename,
                detail={"operation": op.operation, "source_rows": result.get("source_rows")})
    return result
