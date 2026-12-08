"""Chat endpoints (Phase 5): POST /api/chat runs the LangGraph workflow;
conversation list/message history come from the app-DB message log.

Conversations are strictly per-user: another user's conversation id is
indistinguishable from a nonexistent one (404).
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user
from app.core.errors import AppError
from app.database.models import ChatMessage, Conversation, Role
from app.database.session import get_db
from app.database.resources import business_tenant_scope
from app.company.storage_scope import deployment_id, record_scope
from app.monitoring.audit import write_audit
from app.workflows.graph import get_workflow

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str
    conversation_id: int | None = None


def conversation_principal(user):
    from app.company.tenant import resolve_tenant
    tenant = user.tenant or resolve_tenant()
    return hashlib.sha256(json.dumps([tenant.company_id, tenant.deployment_id,
        tenant.profile_version, user.id, user.role.value, user.business_user_id],
        separators=(",", ":")).encode()).hexdigest()


def _own_conversation(db: Session, user: CurrentUser, conversation_id: int) -> Conversation:
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == user.id, record_scope(Conversation), Conversation.principal_digest == conversation_principal(user))
        .one_or_none()
    )
    if conv is None:
        err = AppError("Conversation not found")
        err.status_code = 404
        raise err
    return conv


@router.post("")
def chat(
    payload: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.conversation_id is not None:
        conv = _own_conversation(db, user, payload.conversation_id)
    else:
        conv = Conversation(user_id=user.id, title=payload.message.strip()[:80], deployment_id=deployment_id(), principal_digest=conversation_principal(user))
        db.add(conv)
        db.commit()
        db.refresh(conv)

    with business_tenant_scope(user.tenant):
        result = get_workflow().chat(
            user_id=user.id,
            user_email=user.email,
            role=user.role.value,
            business_user_id=user.business_user_id,
            conversation_id=conv.id,
            message=payload.message,
        )

    # Enforce disclosure at the API boundary, including after a role downgrade.
    result["sql"] = result.get("sql") if user.role == Role.admin else None
    result["query_details"] = result.get("query_details") if result["sql"] else None
    if user.role != Role.admin:
        result.pop("candidate_diagnostics", None)
        result.pop("result_columns", None)
    db.add(ChatMessage(conversation_id=conv.id, role="user",
                       text=payload.message, route=result["route"]))
    db.add(ChatMessage(conversation_id=conv.id, role="assistant",
                       text=result["answer"], route=result["route"],
                       generated_sql=result["sql"]))
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()

    write_audit(
        db, actor=user.email, action="chat.turn", target=f"conversation:{conv.id}",
        detail={"route": result["route"], "language": result["language"],
                "usage": result["usage"],
                "routing": (result["verification"] or {}).get("routing"),
                "db_status": (result["verification"] or {}).get("db_status"),
                "doc_status": (result["verification"] or {}).get("doc_status")},
    )
    return result


@router.get("/conversations")
def list_conversations(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == user.id, record_scope(Conversation))
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    out = []
    for c in convs:
        count = (
            db.query(ChatMessage)
            .filter(ChatMessage.conversation_id == c.id)
            .count()
        )
        out.append({
            "id": c.id, "title": c.title,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None,
            "message_count": count,
        })
    return {"conversations": out}


@router.get("/conversations/{conversation_id}/messages")
def conversation_messages(
    conversation_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    conv = _own_conversation(db, user, conversation_id)
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conv.id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return {
        "conversation_id": conv.id,
        "messages": [
            {"id": m.id, "role": m.role,
             "text": ("Database metadata is restricted to administrators."
                      if m.role == "assistant" and m.route == "schema_metadata" and user.role != Role.admin
                      else m.text), "route": m.route,
             "sql": m.generated_sql if user.role == Role.admin and m.role == "assistant" else None,
             "created_at": m.created_at.isoformat() if m.created_at else None}
            for m in msgs
        ],
    }
