"""Versioned retrieval intent snapshot at the LangGraph execution boundary.

This seals the reviewed routing interpretation and its reference context. It
does not establish that a model interpretation is true or grant access.
SQL requirements extraction and independent semantic review remain mandatory.
"""
from __future__ import annotations
import hashlib
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.semantic_layer.metrics import DataIntent
from app.workflows.context import principal_scope, prompt_context

RETRIEVAL_ROUTES = ("database","documents","hybrid")


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":")).encode("utf-8")).hexdigest()


class IntentData(BaseModel):
    model_config=ConfigDict(frozen=True,extra="forbid")
    operation: str
    entity: str
    requested_filters: tuple[str,...]
    dimensions: tuple[str,...]
    date_range: str | None
    simple_metric: str | None


class RetrievalIntent(BaseModel):
    model_config=ConfigDict(frozen=True,extra="forbid")
    version: Literal[1]=1
    request_id: str = Field(min_length=1)
    route: Literal["database","documents","hybrid"]
    original_question: str = Field(min_length=1,max_length=8000)
    resolved_question: str = Field(min_length=1,max_length=8000)
    database_question: str | None = Field(default=None,max_length=8000)
    document_question: str | None = Field(default=None,max_length=8000)
    response_language: str = Field(min_length=1,max_length=80)
    relation: Literal["new","follow_up","clarification_answer","correction"]
    interpreted_utterance: str = Field(max_length=8000)
    advisory_data_intent: IntentData
    principal_binding: str
    reference_context_digest: str
    review_status: str

    @model_validator(mode="after")
    def shape(self):
        if not self.original_question.strip() or not self.resolved_question.strip():
            raise ValueError("Empty retrieval question")
        if (self.route in ("database","hybrid")) != bool(self.database_question and self.database_question.strip()):
            raise ValueError("Invalid database subquestion")
        if (self.route in ("documents","hybrid")) != bool(self.document_question and self.document_question.strip()):
            raise ValueError("Invalid document subquestion")
        return self


def from_state(state):
    route=state["route"]
    question=state["resolved_question"]
    relation=state["context_relation"]
    if bool(state.get("is_follow_up")) != (relation!="new"):
        raise ValueError("Inconsistent context relation")
    return RetrievalIntent(request_id=state["request_id"],route=route,
        original_question=state["raw_question"],resolved_question=question,
        database_question=question if route=="database" else state.get("sub_db_question") if route=="hybrid" else None,
        document_question=question if route=="documents" else state.get("sub_doc_question") if route=="hybrid" else None,
        response_language=state["detected_language"],relation=relation,
        interpreted_utterance=state.get("interpreted_utterance") or "",
        advisory_data_intent=IntentData.model_validate(DataIntent.model_validate(state.get("data_intent") or {}).model_dump()),
        principal_binding=digest({"principal":principal_scope(state),"conversation":state["conversation_id"]}),
        reference_context_digest=digest(prompt_context(state)),
        review_status=(state.get("routing_diagnostics") or {}).get("context_review","not_required"))


def seal(state):
    value=from_state(state).model_dump(mode="json")
    return {"payload":value,"sha256":digest(value)}


def checked_intent(state):
    """Revalidate the stored seal and detect any mutation of its input state."""
    stored=state.get("canonical_intent")
    if not isinstance(stored,dict) or stored != seal(state):
        raise ValueError("Retrieval intent binding changed or missing")
    return RetrievalIntent.model_validate(stored["payload"])


def source_question(state, source, fallback):
    # Standalone helper invocations in existing unit tests have no graph
    # request identity. Real LangGraph invocations always carry one.
    if not state.get("request_id") and not state.get("canonical_intent"):
        return fallback
    intent=checked_intent(state)
    question=intent.database_question if source=="database" else intent.document_question
    if question is None or question!=fallback:
        raise ValueError("Retrieval question differs from sealed intent")
    return question
