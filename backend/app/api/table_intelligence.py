"""Opt-in current-company descriptive metadata review; admin only."""
from __future__ import annotations
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, require_role
from app.core.config import PROJECT_ROOT, get_settings
from app.database.models import Role, AuditLog, SemanticTableRevision
from app.database.session import get_db
from app.schema_catalog.service import load_catalog
from app.semantic_layer.table_registry import ReviewInput, current_binding, digest, latest, publish, rollback

router = APIRouter(prefix="/api/admin/database-intelligence", tags=["database-intelligence"])
_admin = Depends(require_role(Role.admin))


def enabled():
    if not get_settings().semantic_table_review_ui_enabled:
        raise HTTPException(403, "Database Intelligence review is disabled.")


def load_proposal(expected):
    # Fixed server-controlled paths. No request path, credentials or live DB calls.
    folder = PROJECT_ROOT / "storage/private/table_intelligence" / expected["company_id"]
    path = folder / f"v{expected['profile_version']}.{expected['schema_digest']}.proposals-v2.json"
    if not path.is_file():
        return None
    if folder.is_symlink() or path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("Invalid proposal artifact")
    draft = json.loads(path.read_text(encoding="utf-8"))
    if draft.get("state") != "unconfirmed" or any(draft.get(k) != v for k,v in expected.items()):
        raise ValueError("Stale proposal")
    return draft


@router.get("")
def status(user: CurrentUser = _admin, db: Session = Depends(get_db)):
    enabled()
    expected, visible = current_binding(load_catalog())
    current = latest(db, expected["company_id"])
    rows = db.scalars(select(SemanticTableRevision).where(
        SemanticTableRevision.company_id == expected["company_id"]
    ).order_by(SemanticTableRevision.revision.desc()).limit(50)).all()
    def matches(row):
        return all(getattr(row, k) == v for k,v in expected.items())
    try:
        draft = load_proposal(expected)
        proposal_error = False
    except (OSError, ValueError, KeyError):
        draft = None
        proposal_error = True
    # Return only currently visible proposal columns; reject malformed or stale
    # entries, not a partially redacted business description.
    tables = {}
    if draft is not None:
        for name, item in draft.get("tables", {}).items():
            proposal = item.get("proposal") or {}
            if (name in visible and item.get("state") == "pending_review"
                    and set(proposal.get("column_meanings", {})) == set(visible[name]["columns"])):
                tables[name] = proposal
    return {"binding": expected, "visible_table_count": len(visible),
        "latest_revision": current.revision if current else 0,
        "active_table_count": len(current.tables) if current and matches(current) else 0,
        "runtime_enabled": get_settings().semantic_table_registry_enabled,
        "proposal_digest": digest(draft) if draft is not None else None,
        "proposal_error": proposal_error, "tables": tables,
        "history": [{"revision": row.revision, "table_count": len(row.tables),
                     "created_at": row.created_at, "rollback_allowed": matches(row),
                     "rollback_from": row.rollback_from} for row in rows]}


def finish(db, row, user, action):
    db.add(AuditLog(actor=user.email, action=action, target=row.company_id,
                    detail_json={"revision": row.revision, "schema_digest": row.schema_digest,
                                 "table_count": len(row.tables)}))
    result = {"revision": row.revision, "table_count": len(row.tables)}
    db.commit()
    return result


@router.post("/publish")
def publish_review(body: ReviewInput, user: CurrentUser = _admin, db: Session = Depends(get_db)):
    enabled()
    try:
        expected, visible = current_binding(load_catalog())
        draft = load_proposal(expected)
        if draft is None:
            raise ValueError("Missing proposal")
        row = publish(db, body, draft, expected, visible, actor=user.email)
        return finish(db, row, user, "semantic_tables.publish")
    except (ValueError, OSError, KeyError, IntegrityError):
        db.rollback()
        raise HTTPException(409, "Review rejected: stale proposal, invalid metadata or concurrent revision.") from None


class RollbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    expected_revision: int = Field(ge=1)
    confirmed: StrictBool


@router.post("/rollback")
def rollback_review(body: RollbackInput, user: CurrentUser = _admin, db: Session = Depends(get_db)):
    enabled()
    if not body.confirmed:
        raise HTTPException(400, "Explicit confirmation required.")
    try:
        expected, visible = current_binding(load_catalog())
        row = rollback(db, expected, visible, revision=body.revision,
                       expected_revision=body.expected_revision, actor=user.email)
        return finish(db, row, user, "semantic_tables.rollback")
    except (ValueError, IntegrityError):
        db.rollback()
        raise HTTPException(409, "Rollback rejected: stale schema, scope or revision.") from None
