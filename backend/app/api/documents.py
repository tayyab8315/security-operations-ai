"""Document endpoints (Phase 4): upload, grounded query, delete."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user
from app.core.errors import PermissionDeniedError
from app.database.models import Document, Role
from app.database.session import get_db
from app.company.storage_scope import record_scope
from app.ingestion.service import delete_document, ingest_document
from app.monitoring.audit import write_audit
from app.rag import service as rag_service

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    allowed_roles: str | None = Form(default=None),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    from app.core.config import get_settings
    from app.ingestion.service import UploadValidationError
    limit=get_settings().document_max_size_mb*1024*1024
    data = await file.read(limit+1)
    if len(data)>limit:
        raise UploadValidationError("File exceeds upload size limit")
    # Non-admin uploads default to private, not company-wide sharing.
    roles = None if user.role == Role.admin else []
    if allowed_roles:
        roles = [r.strip() for r in allowed_roles.split(",") if r.strip()]
        valid = {r.value for r in Role}
        bad = [r for r in roles if r not in valid]
        if bad:
            from app.ingestion.service import UploadValidationError

            raise UploadValidationError(f"Unknown role(s): {bad}")
        # Only admins may restrict a document's audience.
        if user.role != Role.admin and roles != [user.role.value]:
            raise PermissionDeniedError("Only admins may set document audiences")
    doc = ingest_document(
        db, owner_id=user.id, owner_email=user.email,
        filename=file.filename or "upload", data=data, title=title,
        allowed_roles=roles,
    )
    return {
        "id": doc.id, "title": doc.title, "filename": doc.filename,
        "status": doc.status, "chunk_count": doc.chunk_count,
        "allowed_roles": doc.allowed_roles, "sha256": doc.sha256,
    }


class DocumentQuery(BaseModel):
    question: str = Field(min_length=1,max_length=4000)
    top_k: int | None = Field(default=None,ge=1,le=30)


@router.post("/query")
def query_documents(
    body: DocumentQuery,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    result = rag_service.answer_question(
        query=body.question, user_id=user.id, role=user.role.value
    ) if body.top_k is None else _query_with_topk(body, user)
    write_audit(db, actor=user.email, action="document.query",
                target=None,
                detail={"question": body.question[:200], "status": result["status"],
                        "chunks": len(result.get("chunks", []))})
    return {
        "status": result["status"],
        "answer": result["answer"],
        "citations": result["citations"],
        "retrieved": [
            {"doc_id": c["doc_id"], "title": c["title"], "section": c["section"],
             "page": c["page"], "rrf_score": c["rrf_score"], "dense_score": c["dense_score"]}
            for c in result.get("chunks", [])
        ],
    }


def _query_with_topk(body: DocumentQuery, user: CurrentUser) -> dict:
    results = rag_service.retrieve(
        query=body.question, user_id=user.id, role=user.role.value, top_k=body.top_k
    )
    return {"status": "retrieved_only", "answer": None, "citations": [], "chunks": results}


@router.get("")
def list_documents(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Documents visible to the caller: their own uploads, documents whose
    allowed_roles include their role, and (for admins) everything."""
    docs = db.query(Document).filter(record_scope(Document)).order_by(Document.id.desc()).all()
    visible = []
    for d in docs:
        if (
            user.role == Role.admin
            or d.owner_id == user.id
            or user.role.value in (d.allowed_roles or [])
        ):
            visible.append({
                "id": d.id, "title": d.title, "filename": d.filename,
                "status": d.status, "chunk_count": d.chunk_count,
                "allowed_roles": d.allowed_roles, "owner_id": d.owner_id,
                "size": d.size,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            })
    return {"documents": visible}


@router.delete("/{doc_id}")
def remove_document(
    doc_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.query(Document).filter(Document.id == doc_id, record_scope(Document)).one_or_none()
    if doc is None:
        from app.core.errors import AppError

        raise AppError("Document not found")
    if user.role != Role.admin and doc.owner_id != user.id:
        raise PermissionDeniedError("Only the owner or an admin may delete this document")
    delete_document(db, doc=doc, actor_email=user.email)
    return {"deleted": doc_id}
