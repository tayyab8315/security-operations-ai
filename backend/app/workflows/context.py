"""Bounded, principal-bound LangGraph conversation context.

Message reducer state is persisted by the existing PostgreSQL checkpointer.
Prior responses and verified result samples help resolve references; they
are NOT current evidence, instructions, permissions, or executable SQL.
No language-specific token matching, question templates, or model calls.
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage

from app.company.registry import get_company_profile

MAX_MESSAGES = 16
MAX_MESSAGE_CHARS = 1600
MAX_QUESTION_CHARS = 8000
MAX_RESULT_ROWS = 5
MAX_RESULT_COLUMNS = 12
MAX_CELL_CHARS = 240


def clipped(value, limit=MAX_MESSAGE_CHARS):
    if not isinstance(value,str):
        return ""
    return value if len(value)<=limit else value[:limit-1]+"…"


def principal_scope(state):
    from app.company.tenant import resolve_tenant
    profile=get_company_profile()
    tenant=resolve_tenant(profile=profile)
    return {"user_id":state.get("user_id"),"role":state.get("role"),
            "business_user_id":state.get("business_user_id"),
            "company_id":profile.id,"profile_version":profile.version,
            "deployment_id":tenant.deployment_id}


def message_history(state):
    """Project native messages into explicitly untrusted prompt data."""
    result=[]
    for m in (state.get("messages") or [])[-MAX_MESSAGES:]:
        if isinstance(m,(HumanMessage,AIMessage)) and isinstance(m.content,str):
            result.append({"role":"user" if isinstance(m,HumanMessage) else "assistant",
                           "text":clipped(m.content)})
    return result


def previous_user_questions(state):
    return [m["text"] for m in message_history(state) if m["role"]=="user"]


def prompt_context(state):
    return {"recent_messages":message_history(state),
            "previous_turn":state.get("previous_turn") or None,
            "last_verified_turn":state.get("last_verified_turn") or None,
            "pending_clarification":state.get("pending_clarification") or None}


def reset_for_principal(state):
    scope=principal_scope(state)
    if state.get("memory_scope")==scope and scope["user_id"] is not None:
        return {"memory_scope":scope}
    # Old checkpoints have no principal binding for their history. Do not
    # import that history across a possibly changed role/identity. The
    # durable application chat log is untouched.
    return {"memory_scope":scope,
            "messages":[RemoveMessage(id=m.id) for m in (state.get("messages") or []) if m.id],
            "history":[],"previous_turn":{},"last_verified_turn":{},
            "pending_clarification":{},"context_summary":""}


def _intent_snapshot(value):
    value=value if isinstance(value,dict) else {}
    return {
        "operation":clipped(value.get("operation"),160),
        "entity":clipped(value.get("entity"),240),
        "requested_filters":[clipped(x,400) for x in (value.get("requested_filters") or [])[:40] if isinstance(x,str)],
        "dimensions":[clipped(x,240) for x in (value.get("dimensions") or [])[:20] if isinstance(x,str)],
        "date_range":clipped(value.get("date_range"),400) or None,
        "simple_metric":clipped(value.get("simple_metric"),100) or None,
    }


def _cell(value):
    if value is None or isinstance(value,(int,float,bool)):
        return value
    return clipped(str(value),MAX_CELL_CHARS)


def persist_context(state):
    """Append messages and bounded structured state; never append old evidence."""
    req=state["request_id"]
    raw=clipped(state.get("raw_question"),MAX_QUESTION_CHARS)
    answer=clipped(state.get("final_answer"))
    old=state.get("messages") or []
    # Keep at most eight complete turns in the active checkpoint.
    remove=[RemoveMessage(id=m.id) for m in old[:max(0,len(old)+2-MAX_MESSAGES)] if m.id]
    updates={"messages":[*remove,HumanMessage(content=clipped(raw),id=req+":user"),
                         AIMessage(content=answer,id=req+":assistant")],"history":[]}
    route=state.get("route") or ""
    relation=state.get("context_relation") or "unresolved"
    denied=bool(state.get("denial"))
    turn={"request_id":req,"question":raw,
          "resolved_question":clipped(state.get("resolved_question"),MAX_QUESTION_CHARS),
          "route":route,"relation":relation,
          "interpreted_utterance":clipped(state.get("interpreted_utterance"),MAX_QUESTION_CHARS),
          "intent":_intent_snapshot(state.get("data_intent"))}
    sealed=state.get("canonical_intent") or {}
    if sealed.get("sha256"):
        turn["intent_contract"]={"version":1,"sha256":sealed["sha256"]}
    updates["previous_turn"]=turn
    updates["context_summary"]="route="+route
    pending=state.get("pending_clarification") or {}
    if route=="clarification" and not denied and answer:
        # Carry the original request across successive clarifications;
        # keep the latest resolved proposal and actual question separately.
        updates["pending_clarification"]={
            "original_question":pending.get("original_question",raw) if relation=="clarification_answer" else raw,
            "resolved_question":turn["resolved_question"],
            "clarification_question":clipped(state.get("clarification_question") or answer),
            "intent":turn["intent"],"request_id":req}
    elif route=="technical_error" and relation in ("clarification_answer","correction","follow_up","unresolved") and pending:
        updates["pending_clarification"]=pending
    else:
        updates["pending_clarification"]={}
    db=state.get("db_result") or {}
    if (not denied and route in ("database","hybrid") and db.get("status")=="ok"
            and (db.get("verification") or {}).get("verified") is True):
        rows=db.get("rows") or []
        cols=[clipped(x,120) for x in (db.get("columns") or [])[:MAX_RESULT_COLUMNS] if isinstance(x,str)]
        # Keep only bounded result metadata and samples, not SQL, model
        # diagnostics, credentials, raw documents or full result sets.
        samples=[{k:_cell(row[k]) for k in cols if k in row} for row in rows[:MAX_RESULT_ROWS] if isinstance(row,dict)]
        semantic_contract=(db.get("verification") or {}).get("semantic_contract")
        if isinstance(semantic_contract,dict):
            # This was produced by the verified SQL engine, not the router.
            # It is historical semantic reference material, never an access grant.
            import json
            if len(json.dumps(semantic_contract,ensure_ascii=False))<=10000:
                turn["semantic_contract"]=semantic_contract
        updates["last_verified_turn"]={**turn,"answer_excerpt":answer,
            "columns":cols,"result_sample":samples,"returned_row_count":len(rows),
            "sample_is_partial":len(rows)>MAX_RESULT_ROWS or len(db.get("columns") or [])>MAX_RESULT_COLUMNS,
            "historical_only":True}
    return updates
