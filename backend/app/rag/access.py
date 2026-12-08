"""Recheck vector candidates against authoritative app DB permissions.

Vector filters are an optimization and first barrier; stale, orphaned or
misbound points must not reach any model or API response. Fail closed on DB
failure. Only indexed chunks belonging to a current accessible document
are admitted, with citation metadata taken from the application database.
"""
from sqlalchemy import select
from app.database.models import Document, DocumentChunk, Role
from app.database.session import get_session_factory
from app.company.storage_scope import record_scope


def authorized_candidates(rows, *, user_id, role, session=None):
    if not rows or type(user_id) is not int or role not in {r.value for r in Role}:
        return []
    ids={r.get("chunk_id") for r in rows if type(r.get("chunk_id")) is int}
    if not ids:
        return []
    if session is None:
        with get_session_factory()() as db:
            return authorized_candidates(rows,user_id=user_id,role=role,session=db)
    records=session.execute(select(DocumentChunk,Document).join(
        Document,Document.id==DocumentChunk.document_id).where(
        DocumentChunk.id.in_(ids),Document.status=="indexed",record_scope(Document))).all()
    allowed={ch.id:(ch,d) for ch,d in records
             if d.owner_id==user_id or role in (d.allowed_roles or [])}
    result=[]
    for row in rows:
        match=allowed.get(row.get("chunk_id"))
        if match is None:
            continue
        ch,d=match
        if row.get("deployment_id") != d.deployment_id:
            continue
        if row.get("doc_id")!=d.id or not ch.point_id or str(row.get("point_id"))!=ch.point_id:
            continue
        if not isinstance(row.get("text"),str) or not row["text"].strip():
            continue
        result.append({**row,"title":d.title,"section":ch.section,"page":ch.page})
    return result
