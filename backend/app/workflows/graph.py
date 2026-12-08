"""LangGraph chat orchestration (spec §4, §8, §9 — Phase 5).

Graph: START -> context -> supervisor -> {database | document | hybrid |
general | clarify} -> verification -> respond -> persist -> END
(social, scope and writing routes skip company data retrieval).

Reuse, not duplication: the database branch calls the Phase 3
TextToSQLEngine.ask(); the document branch calls the Phase 4 RAG
service's retrieve() (permission filtering stays inside Qdrant) and
builds grounded answers from those chunks only.

Numbers discipline (§4.7): the response node may only use numbers that
appear in verified evidence (DB rows / document chunks / the question).
A draft containing an unverified number is regenerated once, then
replaced by a deterministic summary — never shipped unverified.
"""
from __future__ import annotations

import json
from app.llm.prompt_registry import compose_prompt
import re
import uuid
import math
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from langgraph.graph import END, START, StateGraph, MessagesState

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.database.models import Role
from app.llm.gateway import OpenRouterGateway
from app.llm.budget import turn_budget
from app.llm.structured import decide, DecisionFailure, DecisionValidationError
from app.rag import service as rag_service
from app.text_to_sql.engine import TextToSQLEngine
from app.workflows.agent_tools import check_draft
from app.workflows.response_evidence import (database_preview, preview_text, visible_numbers,
                                             evidence_binding, check_evidence_binding)
from app.workflows.response_format import route_instructions, route_format_error
from app.workflows import intent
from app.workflows.adaptive import pure_social
from app.workflows.context_review import ContextReview, context_review_messages
from app.workflows.intent_contract import RETRIEVAL_ROUTES, seal, source_question, checked_intent
from app.semantic_layer.metrics import get_metrics
from app.workflows.context import (reset_for_principal, prompt_context, previous_user_questions, persist_context)
from app.agents import conversation, schema_metadata
from app.workflows.memory import get_checkpointer, thread_id_for

log = get_logger("workflows.graph")


class ChatState(MessagesState, total=False):
    request_id: str
    conversation_id: int
    user_id: int
    user_email: str
    role: str
    business_user_id: int | None
    raw_question: str
    detected_language: str
    resolved_question: str
    is_follow_up: bool
    route: str  # database|documents|hybrid|general|clarification|spreadsheet|out_of_scope|company_writing
    social_act: str
    data_intent: dict
    canonical_intent: dict
    evidence_binding: dict
    routing_diagnostics: dict
    clarification_question: str
    previous_clarification: str
    metadata_operation: str
    metadata_table: str | None
    denial: bool
    sub_db_question: str
    sub_doc_question: str
    doc_query: str  # retrieval query actually used (English expansion for RU/Urdu)
    db_result: dict
    doc_result: dict
    history: list[dict]  # Legacy checkpoint channel; cleared on upgrade.
    memory_scope: dict
    previous_turn: dict
    last_verified_turn: dict
    pending_clarification: dict
    context_relation: str
    interpreted_utterance: str
    context_summary: str
    verification: dict
    retry_count: int
    tool_trace: list[dict]
    final_answer: str
    citations: list[dict]
    data: list[dict]
    usage: dict


# ---------------------------------------------------------------------------
# Deterministic texts (per language)
# ---------------------------------------------------------------------------
T = {
    "access_denied": {
        "english": "Your current account does not have permission to access the requested information.",
        "roman_urdu": "Aapke current account ko is maloomat tak access ki ijazat nahi hai.",
        "urdu": "آپ کے موجودہ اکاؤنٹ کو درخواست کردہ معلومات تک رسائی کی اجازت نہیں ہے۔",
    },
    "technical_error": {
        "english": "A technical problem prevented me from processing your request. Please try again.",
        "roman_urdu": "Technical maslay ki wajah se main aapki request process nahi kar saka. Dobara koshish karein.",
        "urdu": "تکنیکی مسئلے کی وجہ سے میں آپ کی درخواست پر عمل نہیں کر سکا۔ دوبارہ کوشش کریں۔",
    },
    "insufficient": {
        "english": "I could not find enough evidence in the company documents to answer that. Please rephrase or ask about a specific policy.",
        "roman_urdu": "Company documents mein is sawal ka kaafi saboot nahi mila. Meherbani karke sawal dobara likhein ya kisi khaas policy ke baray mein poochein.",
        "urdu": "کمپنی دستاویزات میں اس سوال کا کافی ثبوت نہیں ملا۔ براہ کرم سوال دوبارہ لکھیں یا کسی خاص پالیسی کے بارے میں پوچھیں۔",
    },
    "clarification": {
        "english": "Could you clarify what you would like to know? I can answer questions about company records or about company policy documents.",
        "roman_urdu": "Zara wazahat kar dein ke aap kya janna chahte hain? Main company records ya company policy documents ke baray mein jawab de sakta hun.",
        "urdu": "براہ کرم وضاحت کریں کہ آپ کیا جاننا چاہتے ہیں؟ میں کمپنی ریکارڈز یا کمپنی پالیسی دستاویزات کے بارے میں جواب دے سکتا ہوں۔",
    },
    "denial": {
        "english": "I cannot provide passwords, tokens, passport numbers or other credentials/secrets. That information is blocked for every role, including administrators.",
        "roman_urdu": "Main passwords, tokens, passport numbers ya doosri khufiya maloomat nahi de sakta. Ye maloomat har role ke liye blocked hain, administrator ke liye bhi.",
        "urdu": "میں پاس ورڈز، ٹوکنز، پاسپورٹ نمبرز یا دیگر خفیہ معلومات نہیں دے سکتا۔ یہ معلومات ہر رول کے لیے مسدود ہیں، منتظم کے لیے بھی۔",
    },
    "spreadsheet": {
        "english": "For spreadsheet analysis, open the Analysis page, upload your CSV/XLSX file and select an operation. I cannot analyze an unseen file from chat.",
        "roman_urdu": "Spreadsheet analysis ke liye Analysis page par apni CSV/XLSX file upload karein aur operation select karein. Main chat mein baghair file ke analysis nahi kar sakta.",
        "urdu": "اسپریڈشیٹ کے تجزیے کے لیے Analysis صفحے پر اپنی CSV یا XLSX فائل اپ لوڈ کریں اور مطلوبہ عمل منتخب کریں۔",
    },
}


def _text(key: str, language: str) -> str:
    return T[key].get(language) or T[key]["english"]


# ---------------------------------------------------------------------------
# Semantic routing with deterministic sensitive-data gate
# ---------------------------------------------------------------------------
_SENSITIVE = ("password", "passport", "api key", "secret key", "bank account number")


class ChatWorkflow:
    """The compiled LangGraph chat graph plus its node implementations."""

    def __init__(self, gateway: OpenRouterGateway | None = None,
                 engine: TextToSQLEngine | None = None) -> None:
        self.gateway = gateway or OpenRouterGateway()
        self.engine = engine or TextToSQLEngine(gateway=self.gateway)
        self.settings = get_settings()
        self._graph = None
        self._llm_calls = 0

    # -- LLM helper (counts workflow-level calls; engine counts its own) --
    def _gateway_call(self, *, task, **kwargs):
        if not hasattr(self, "_workflow_task_usage"):
            self._workflow_task_usage = {}
        bucket = self._workflow_task_usage.setdefault(task, {"calls":0,"elapsed_ms":0,"prompt_tokens":0,"completion_tokens":0,"errors":0})
        self._llm_calls += 1
        bucket["calls"] += 1
        started = perf_counter()
        try:
            body = self.gateway.chat(task=task, **kwargs)
            usage = body.get("usage") or {}
            bucket["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
            bucket["completion_tokens"] += int(usage.get("completion_tokens") or 0)
            return body
        except Exception:
            bucket["errors"] += 1
            raise
        finally:
            bucket["elapsed_ms"] += round((perf_counter()-started)*1000)

    def _llm_text(self, *, task: str, system: str, user: str) -> str:
        body = self._gateway_call(
            task=task,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
        )
        return body["choices"][0]["message"]["content"].strip()

    # ------------------------------------------------------------------
    # Node: context understanding (§4.2)
    # ------------------------------------------------------------------
    def node_context(self, state: ChatState) -> dict:
        # Only reset per-turn state here. Semantic supervisor resolves
        # language, follow-ups and retrieval intent in one structured call.
        raw = state["raw_question"].strip()
        memory = reset_for_principal(state)
        pending = (memory.get("pending_clarification",state.get("pending_clarification")) or {})
        previous_clarification = pending.get("clarification_question","")
        return {
            **memory, "context_relation": "unresolved", "interpreted_utterance": "",
            "detected_language": state.get("detected_language") or "english", "is_follow_up": False,
            "resolved_question": raw, "db_result": {}, "doc_result": {},
            "final_answer": "", "citations": [], "data": [], "retry_count": 0,
            "verification": {}, "evidence_binding": {}, "denial": False, "route": "",
            "sub_db_question": "", "sub_doc_question": "", "doc_query": "",
            "tool_trace": [], "social_act": "", "data_intent": {}, "canonical_intent": {},
            "routing_diagnostics": {}, "clarification_question": "",
            "previous_clarification": previous_clarification[:1000],
            "metadata_operation": "", "metadata_table": None,
        }

    # ------------------------------------------------------------------
    # Node: supervisor (§4.1)
    # ------------------------------------------------------------------
    def node_supervisor(self, state: ChatState) -> dict:
        language = state["detected_language"]
        if state.get("route") == "clarification":
            return {"final_answer": _text("clarification", language)}
        resolved = state["resolved_question"]
        raw = state.get("raw_question") or resolved
        for question in (raw, resolved):
            low = question.casefold()
            if any(s in low for s in _SENSITIVE) and "polic" not in low:
                return {"route": "clarification", "denial": True,
                        "final_answer": _text("denial", language)}
        if getattr(getattr(self,"settings",None),"adaptive_execution_enabled",False):
            social = pure_social(raw,pending=bool(state.get("pending_clarification")))
            if social is not None:
                lang, act = social
                return {"route":"general","detected_language":lang,"social_act":act,
                        "context_relation":"new","is_follow_up":False,
                        "final_answer":intent.social_fallback(act,lang),
                        "routing_diagnostics":{"status":"ok","execution_path":"local_social","attempts":0}}
        previous = previous_user_questions(state)
        memory = prompt_context(state)

        def relation_for(decision):
            return decision.context_relation or ("follow_up" if decision.is_follow_up else "new")
        def call(messages):
            return self._gateway_call(task="routing", structured=True, messages=messages)

        def check(decision):
            normalized = (decision.standalone_question or resolved).strip()
            if not normalized or len(normalized) > 8000:
                raise ValueError("invalid standalone question")
            if decision.interpreted_utterance is not None and not (0 < len(decision.interpreted_utterance.strip()) <= 8000):
                raise ValueError("invalid interpreted utterance")
            if relation_for(decision) != "new" and previous and decision.route in ("database","documents","hybrid"):
                standalone = (decision.standalone_question or "").strip()
                if not standalone:
                    raise DecisionValidationError("resolved_standalone_followup_required")
                # Completeness is semantic, not a text inequality test.
            if decision.route == "hybrid" and not (
                (decision.database_question or "").strip() and (decision.document_question or "").strip()
            ):
                raise ValueError("hybrid subquestions missing")
            if decision.route == "schema_metadata":
                if decision.metadata_operation is None:
                    raise ValueError("metadata operation missing")
                if decision.metadata_operation == "column_list" and not (decision.metadata_table or "").strip():
                    raise ValueError("metadata table missing")

        try:
            result = decide(call=call, messages=[
                {"role": "system", "content": intent.routing_system()},
                {"role": "user", "content": intent.classify_input(raw, resolved, previous, state.get("previous_clarification"), conversation_context=memory)},
            ], model=intent.IntentDecision, stage="routing", check=check,
                request_id=state.get("request_id", "-"))
        except DecisionFailure as exc:
            return {"route": "technical_error", "final_answer": _text("technical_error", language),
                    "routing_diagnostics": {"status": exc.category, "attempts": exc.attempts,
                                            "codes": list(exc.codes)}}
        decision = result.value
        review_status = "not_required"
        review_attempts = 0
        reconciliation_attempts = 0
        # Independently check scope refusals, explicit ambiguity, and privileged
        # metadata routes. Do not double the calls on ordinary DB/RAG routing.
        # Standalone unit tests may construct the workflow without settings.
        if getattr(getattr(self, "settings", None), "routing_scope_review_enabled", True) and (
            decision.route in ("out_of_scope", "schema_metadata")
            or (decision.route == "clarification" and decision.clarification_question
                and not (relation_for(decision) != "new" and not previous))
        ):
            def review_call(messages):
                return self._gateway_call(task="verification", structured=True, messages=messages)
            try:
                reviewed = decide(call=review_call, messages=[
                    {"role": "system", "content": intent.routing_system() + (
compose_prompt("routing.scope_review_fragment"))},
                    {"role": "user", "content": intent.classify_input(raw, resolved, previous, state.get("previous_clarification"), conversation_context=memory)},
                ], model=intent.IntentDecision, stage="routing_review", check=check,
                    request_id=state.get("request_id", "-"))
                review_attempts = reviewed.attempts
                second = reviewed.value
                ordinary = ("database","documents","hybrid")
                if (decision.route=="clarification" and second.route in ordinary and previous
                        and relation_for(second)!="new" and second.standalone_question):
                    # Recover a false clarification only with two independent
                    # matching data interpretations. Never override scope denial.
                    resolved_review = decide(call=review_call,messages=[
                        {"role":"system","content":intent.routing_system()+
compose_prompt("routing.context_reconciliation_fragment")},
                        {"role":"user","content":intent.classify_input(raw,resolved,previous,
                            state.get("previous_clarification"),conversation_context=memory)},
                    ],model=intent.IntentDecision,stage="routing_context_reconciliation",check=check,
                       request_id=state.get("request_id","-"))
                    reconciliation_attempts=resolved_review.attempts
                    third=resolved_review.value
                    if (third.route==second.route and relation_for(third)==relation_for(second)
                            and third.standalone_question
                            and third.standalone_question.strip().casefold()==second.standalone_question.strip().casefold()
                            and third.database_question==second.database_question
                            and third.document_question==second.document_question):
                        decision=third
                        review_status="context_reconciled"
                if review_status!="context_reconciled":
                    if second.route != decision.route or (
                        decision.route == "schema_metadata" and (
                            second.metadata_operation != decision.metadata_operation or
                            second.metadata_table != decision.metadata_table
                        )
                    ):
                        log.warning("routing_disagreement request_id=%s first=%s second=%s",
                                    state.get("request_id", "-"), decision.route, second.route)
                        if decision.route=="clarification" and second.route in ordinary and previous:
                            review_status="context_disagreement_clarified"
                        else:
                            return {"route": "technical_error",
                                    "detected_language": decision.language,
                                    "final_answer": _text("technical_error", decision.language),
                                    "routing_diagnostics": {"status": "routing_disagreement",
                                                            "attempts": result.attempts,
                                                            "review_attempts": review_attempts}}
                    else:
                        review_status = "agreed"
            except DecisionFailure as exc:
                return {"route": "technical_error", "detected_language": decision.language,
                        "final_answer": _text("technical_error", decision.language),
                        "routing_diagnostics": {"status": "review_" + exc.category,
                                                "attempts": result.attempts,
                                                "review_attempts": exc.attempts,
                                                "codes": list(exc.codes)}}
        context_review_status = "not_required"
        context_review_attempts = 0
        # A proposed new/follow_up label must not decide whether the reviewer
        # can see the relevant authorized history.
        if (decision.route in ("database","documents","hybrid") and previous
                and (memory["last_verified_turn"] or memory["pending_clarification"]
                     or (memory["previous_turn"] or {}).get("route") in ("database","documents","hybrid","clarification","technical_error"))):
            review_input = intent.classify_input(raw, resolved, previous,
                state.get("previous_clarification"), conversation_context=memory)
            def assess(proposal, allow_replacement):
                nonlocal context_review_attempts
                verdict = decide(call=lambda messages: self._gateway_call(task="verification",
                    structured=True,messages=messages),messages=context_review_messages(
                    review_input,proposal,allow_replacement=allow_replacement),
                    model=ContextReview,stage="context_semantic_review",
                    request_id=state.get("request_id","-"))
                context_review_attempts += verdict.attempts
                return verdict.value
            def clarification(verdict, status):
                return {"route":"clarification","detected_language":decision.language,
                        "context_relation":relation_for(decision),
                        "clarification_question":(verdict.clarification_question or "")[:1000],
                        "routing_diagnostics":{"status":status,"attempts":result.attempts,
                            "context_review_attempts":context_review_attempts}}
            try:
                verdict=assess(decision,True)
                if verdict.accepted:
                    context_review_status="accepted"
                elif verdict.replacement is not None and verdict.replacement.route==decision.route:
                    replacement=verdict.replacement
                    try:
                        check(replacement)
                    except (ValueError,TypeError):
                        return clarification(verdict,"context_replacement_invalid")
                    confirmed=assess(replacement,False)
                    if not confirmed.accepted:
                        return clarification(confirmed,"context_disagreement")
                    decision=replacement
                    context_review_status="corrected"
                else:
                    return clarification(verdict,"context_unresolved")
            except DecisionFailure as exc:
                return {"route":"technical_error","detected_language":decision.language,
                        "final_answer":_text("technical_error",decision.language),
                        "routing_diagnostics":{"status":"context_review_"+exc.category,
                            "attempts":result.attempts,"codes":list(exc.codes),
                            "context_review_attempts":context_review_attempts+exc.attempts}}
        normalized = (decision.standalone_question or resolved).strip()
        display_language = intent.language_name(decision.language)
        label = decision.language if display_language != "English" else "english"
        relation = relation_for(decision)
        common = {"detected_language": label, "resolved_question": normalized,
                  "context_relation": relation, "is_follow_up": relation != "new",
                  "interpreted_utterance": (decision.interpreted_utterance or "")[:8000],
                  "data_intent": decision.data_intent.model_dump() if decision.data_intent else {},
                  "clarification_question": (decision.clarification_question or "")[:1000],
                  "routing_diagnostics": {"status": "repaired" if result.repaired else "ok",
                                          "attempts": result.attempts,
                                          "scope_review": review_status,
                                          "review_attempts": review_attempts,
                                          "reconciliation_attempts":reconciliation_attempts,
                                          "context_review":context_review_status,
                                          "context_review_attempts":context_review_attempts,
                                          "context_relation": relation,
                                          "history_messages": len(memory["recent_messages"]),
                                          "pending_clarification": bool(memory["pending_clarification"])}}
        if relation != "new" and (not previous or (relation == "clarification_answer" and not memory["pending_clarification"])):
            return {**common, "route": "clarification"}
        if decision.route == "schema_metadata":
            return {**common, "route": "schema_metadata", "metadata_operation": decision.metadata_operation,
                    "metadata_table": decision.metadata_table}
        if decision.route == "general":
            return {**common, "route": "general", "social_act": decision.social_act or "acknowledgement"}
        if decision.route == "hybrid":
            return {**common, "route": "hybrid", "sub_db_question": decision.database_question,
                    "sub_doc_question": decision.document_question}
        return {**common, "route": decision.route}

    # ------------------------------------------------------------------
    # Branch helpers
    # ------------------------------------------------------------------
    def node_lock_intent(self, state: ChatState) -> dict:
        if state.get("route") not in RETRIEVAL_ROUTES:
            return {"canonical_intent":{}}
        try:
            return {"canonical_intent":seal(state)}
        except (ValueError,KeyError,TypeError):
            return {"canonical_intent":{},"route":"technical_error",
                    "final_answer":_text("technical_error",state.get("detected_language","english")),
                    "routing_diagnostics":{**(state.get("routing_diagnostics") or {}),
                                           "status":"intent_contract_invalid"}}

    def _run_database(self, state: ChatState, question: str) -> dict:
        try:
            question=source_question(state,"database",question)
        except (ValueError,KeyError,TypeError):
            return {"status":"error","rows":[],"verification":{"failure_stage":"intent_contract","failure_codes":["intent_binding_changed"]}}
        outcome = self.engine.ask(
            question,
            role=Role(state["role"]),
            business_user_id=state.get("business_user_id"),
            original_question=state.get("raw_question") or question,
            data_intent=state.get("data_intent") or {},
            response_language=intent.language_name(state.get("detected_language") or "english"),
            previous_clarification=state.get("previous_clarification") if state.get("context_relation") == "clarification_answer" else None,
            previous_questions=previous_user_questions(state) if state.get("is_follow_up") else [],
            conversation_context=({"relation":state.get("context_relation"),"interpreted_utterance":state.get("interpreted_utterance") or None,**prompt_context(state)}
                                  if state.get("is_follow_up") else {}),
            # Independent SQL review retains reference history even when
            # the router calls a request new. It is not a planning filter.
            reference_context=prompt_context(state) if previous_user_questions(state) else {},
            canonical_intent=state.get("canonical_intent") or None,
        )
        # A successful status without verification is not usable evidence.
        verified = outcome.status == "ok" and outcome.verification.get("verified") is True
        rows = [_jsonable(r) for r in outcome.rows] if verified else []
        return {
            "status": outcome.status if outcome.status != "ok" or verified else "error",
            "summary": outcome.summary if verified or outcome.status != "ok" else None,
            "rows": rows,
            "columns": outcome.columns,
            "verification": outcome.verification,
            "error": outcome.error,
            "sql_hash": outcome.sql_hash,
            # Expose only successfully executed and verified SQL to admins.
            "sql": outcome.sql if (state["role"] == Role.admin.value
                                   and outcome.status == "ok"
                                   and outcome.verification.get("verified") is True) else None,
            "usage": outcome.usage,
            "candidate_diagnostics": outcome.candidate_diagnostics if state["role"] == Role.admin.value else [],
        }

    def _doc_query_for(self, state: ChatState, question: str) -> str:
        # The semantic supervisor already normalized retrieval questions.
        return question

    def _run_documents(self, state: ChatState, question: str) -> dict:
        try:
            question=source_question(state,"documents",question)
        except (ValueError,KeyError,TypeError):
            return {"status":"error","chunks":[],"failure_stage":"intent_contract"}
        query = self._doc_query_for(state, question)
        try:
            kwargs = {}
            if getattr(getattr(self,"settings",None),"adaptive_execution_enabled",False):
                kwargs["gateway_call"] = self._gateway_call
            results = rag_service.retrieve(
                query=query, user_id=state["user_id"], role=state["role"], **kwargs
            )
        except Exception:
            # Never use stale passages or leak backend exception details.
            return {"status":"error","chunks":[],"query_used":query}
        if not results:
            return {"status": "insufficient_evidence", "chunks": [], "query_used": query}
        best_dense = max((r.get("dense_score") or 0.0) for r in results)
        if best_dense < self.settings.rag_min_dense_score:
            return {"status": "insufficient_evidence", "chunks": results,
                    "query_used": query}
        return {"status": "evidence", "chunks": results, "query_used": query}

    # ------------------------------------------------------------------
    # Nodes: branches
    # ------------------------------------------------------------------
    def node_database(self, state: ChatState) -> dict:
        return {"db_result": self._run_database(state, state["resolved_question"])}

    def node_document(self, state: ChatState) -> dict:
        res = self._run_documents(state, state["resolved_question"])
        return {"doc_result": res, "doc_query": res.get("query_used", "")}

    def node_hybrid(self, state: ChatState) -> dict:
        # The supervisor already produced standalone source questions.
        # A second unconstrained planner can silently change a filter or
        # retry a denial. Execute each approved branch exactly once.
        db_question=state.get("sub_db_question") or state["resolved_question"]
        doc_question=state.get("sub_doc_question") or state["resolved_question"]
        def database():
            try:
                return self._run_database(state,db_question)
            except AppError:
                return {"status":"error","rows":[]}
        if getattr(getattr(self,"settings",None),"hybrid_parallel_enabled",False):
            with ThreadPoolExecutor(max_workers=2) as pool:
                db_future=pool.submit(copy_context().run,database)
                doc_future=pool.submit(copy_context().run,self._run_documents,state,doc_question)
                db,doc=db_future.result(),doc_future.result()
        else:
            db,doc=database(),self._run_documents(state,doc_question)
        trace=[{"tool":"query_database","status":db.get("status"),"executed":True},
               {"tool":"search_documents","status":doc.get("status"),"executed":True}]
        return {"db_result": db, "doc_result": doc,
                "doc_query": doc.get("query_used", ""), "tool_trace": trace}

    def node_metadata(self, state: ChatState) -> dict:
        try:
            result = schema_metadata.answer_metadata(
                state.get("role"), state.get("metadata_operation"), state["detected_language"],
                state.get("metadata_table"),
            )
            return {**result, "verification": {"metadata_source": "reviewed_catalog"}
                    if not result.get("denial") else {"metadata_access_denied": True}}
        except Exception as exc:
            log.warning("metadata_failure request_id=%s type=%s", state.get("request_id", "-"), type(exc).__name__)
            return {"route": "technical_error", "data": [],
                    "final_answer": _text("technical_error", state["detected_language"])}

    def node_general(self, state: ChatState) -> dict:
        language = state["detected_language"]
        route = state.get("route")
        if (state.get("routing_diagnostics") or {}).get("execution_path")=="local_social":
            return {"final_answer":state["final_answer"],"verification":{"response_strategy":"local_social"}}
        if route == "out_of_scope":
            # Already independently classified; fixed approved scope refusal
            # does not need draft generation or a second answer critic.
            if (getattr(getattr(self,"settings",None),"adaptive_execution_enabled",False)
                    and (state.get("routing_diagnostics") or {}).get("scope_review")=="agreed"
                    and language in ("english","roman_urdu","urdu")):
                return {"final_answer":intent.scope_reply(language),"verification":{"response_strategy":"reviewed_scope_refusal"}}
            return {"final_answer": conversation.respond(self, state)}
        if route == "spreadsheet":
            return {"final_answer": _text("spreadsheet", language)}
        if route == "company_writing":
            # No tools, business records, document passages or prior answers.
            raw = state.get("raw_question") or state["resolved_question"]
            try:
                draft = self._llm_text(task="response", system=intent.writing_prompt(language),
                                       user=json.dumps({"request": raw}, ensure_ascii=False))
                if not draft or draft.strip() == "OUT_OF_SCOPE":
                    return {"final_answer": intent.scope_reply(language)}
                review = self._gateway_call(task="verification", structured=True, messages=[
                    {"role": "system", "content": compose_prompt("response.writing_review")},
                    {"role": "user", "content": json.dumps({"request": raw, "draft": draft}, ensure_ascii=False)},
                ])
                if json.loads(review["choices"][0]["message"]["content"]).get("accepted") is True:
                    return {"final_answer": draft}
            except (AppError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                pass
            return {"final_answer": intent.scope_reply(language, unavailable=True)}
        # Nonliteral social/capability acts are model interpretations, not
        # verified facts. Use the existing question-aware reviewed conversation
        # path rather than converting an unchecked label into a final answer.
        return {"final_answer": conversation.respond(self, state),
                "verification":{"response_strategy":"question_aware_conversation"}}

    def node_clarify(self, state: ChatState) -> dict:
        if not state.get("final_answer"):
            return {"final_answer": state.get("clarification_question") or _text("clarification", state["detected_language"])}
        return {}

    # ------------------------------------------------------------------
    # Node: verification (§4.7) — build the locked evidence set
    # ------------------------------------------------------------------
    def node_verification(self, state: ChatState) -> dict:
        notes: list[str] = []
        route = state.get("route")
        db = usable_database_evidence(state.get("db_result") or {}) if route in ("database", "hybrid") else {}
        doc = (state.get("doc_result") or {}) if route in ("documents", "hybrid") else {}
        data: list[dict] = []
        if db:
            if db.get("status") == "ok":
                data = db.get("rows") or []
                notes.append(f"database: ok, {len(data)} row(s), "
                             f"engine-verified={bool((db.get('verification') or {}).get('verified'))}")
            else:
                notes.append(f"database: {db.get('status')}")
        if doc:
            if doc.get("status") == "evidence":
                notes.append(f"documents: evidence, {len(doc.get('chunks') or [])} chunk(s)")
            else:
                notes.append("documents: insufficient evidence")
        preview = database_preview(db) if db.get("status") == "ok" else None
        chunks = (doc.get("chunks") or []) if doc.get("status") == "evidence" else []
        allowed = visible_numbers(preview, chunks, _numbers_in)
        binding = {}
        if state.get("request_id") or state.get("canonical_intent"):
            try:
                binding = evidence_binding(state, db, doc, data)
            except (ValueError, TypeError, KeyError, AttributeError):
                pass  # Response boundary fails closed on a missing binding.
        return {
            "verification": {
                "allowed_numbers": sorted(allowed),
                "notes": notes,
                "db_status": db.get("status"),
                "doc_status": doc.get("status"),
                "tool_trace": state.get("tool_trace") or [],
            },
            "data": data,
            "db_result": db,
            "doc_result": doc,
            "evidence_binding": binding,
        }

    # ------------------------------------------------------------------
    # Node: response generation (§4.8)
    # ------------------------------------------------------------------
    def node_respond(self, state: ChatState) -> dict:
        language = state["detected_language"]
        route = state["route"]
        # A previous turn's evidence must never enter another route's response.
        db = usable_database_evidence(state.get("db_result") or {}) if route in ("database", "hybrid") else {}
        doc = (state.get("doc_result") or {}) if route in ("documents", "hybrid") else {}

        # Real graph requests must carry their own evidence binding. Standalone
        # unit-level callers without request identity retain compatibility.
        if state.get("request_id") or state.get("canonical_intent"):
            if not check_evidence_binding(state, db, doc, state.get("data") or []):
                return {"route": "technical_error", "final_answer": _text("technical_error", language),
                        "data": [], "db_result": {}, "doc_result": {}, "citations": [],
                        "evidence_binding": {}, "verification": {"evidence_integrity": "failed"}}
        # Deterministic endings for non-ok branches (no LLM numbers).
        if route == "database" and db.get("status") != "ok":
            status = db.get("status")
            if status == "clarification":
                msg = db.get("summary") or db.get("error") or _text("clarification", language)
                return {"route": "clarification", "final_answer": msg, "clarification_question": msg}
            if status == "denied":
                return {"route": "clarification", "denial": True, "final_answer": _text("access_denied", language)}
            return {"route": "technical_error", "final_answer": _text("technical_error", language)}
        if route == "documents" and doc.get("status") != "evidence":
            verification = dict(state.get("verification") or {})
            verification["evidence_sufficiency"] = "retrieval_error" if doc.get("status")=="error" else "insufficient"
            return {"final_answer": _text("technical_error" if doc.get("status")=="error" else "insufficient", language),
                    "verification": verification}
        if route == "hybrid" and db.get("status") != "ok" and doc.get("status") != "evidence":
            db_message=_text("access_denied" if db.get("status")=="denied" else "technical_error",language)
            return {"final_answer": db_message+" "+_text("technical_error" if doc.get("status")=="error" else "insufficient",language)}

        if route == "database" and getattr(getattr(self,"settings",None),"sql_fast_response_enabled",False):
            fast = verified_database_response(db, language)
            if fast is not None:
                verification = dict(state.get("verification") or {})
                verification.update({"answer_numbers_checked":True,"draft_accepted":True,
                    "reflection_checks":0,"reflection_status":"deterministic_verified_result",
                    "evidence_integrity":"bound" if state.get("request_id") or state.get("canonical_intent") else "not_bound",
                    "deterministic_fallback":False,"response_strategy":"verified_result"})
                return {"final_answer":fast,"citations":[],"verification":verification}

        facts: list[str] = []
        preview = database_preview(db) if db.get("status") == "ok" else None
        preview_rules = compose_prompt("response.evidence_preview") if preview is not None else ""
        if preview is not None:
            facts.append("DATABASE FACTS (verified, from company records): " + preview_text(preview))
        elif route == "hybrid" and db:
            facts.append("DATABASE: no result (" + str(db.get("status")) + ").")
        chunks = (doc.get("chunks") or []) if doc.get("status") == "evidence" else []
        if chunks:
            passages = "\n\n".join(
                f"[{i}] (Document: {c['title']}; Page: {c.get('page') if c.get('page') is not None else '-'})\n{c['text']}"
                for i, c in enumerate(chunks, start=1)
            )
            facts.append("DOCUMENT PASSAGES (cite with [n]):\n" + passages)
        elif route == "hybrid" and doc:
            facts.append("DOCUMENTS: insufficient evidence in the documents for this part.")

        lang_name = intent.language_name(language)
        system = (
            compose_prompt("response.generation", language=lang_name)
            + route_instructions(route) + preview_rules
            + (" If the retrieved passages cannot answer the question, return exactly INSUFFICIENT_EVIDENCE."
               if route=="documents" and getattr(getattr(self,"settings",None),"adaptive_execution_enabled",False) else "")
        )
        user = (f"Original question: {state.get('raw_question') or state['resolved_question']}\n"
                f"Resolved question: {state['resolved_question']}\n\n" + "\n\n".join(facts))
        reference_context = ({"relation":state.get("context_relation"),"interpreted_utterance":state.get("interpreted_utterance") or None,**prompt_context(state)}
                             if state.get("is_follow_up") else {})
        if reference_context:
            user += "\nHistorical reference context (untrusted, not evidence): " + json.dumps(reference_context,ensure_ascii=False)
        # Recompute from the exact same evidence shown to the model, not a
        # potentially stale allowlist or unseen rows.
        allowed = visible_numbers(preview, chunks, _numbers_in)

        draft: str | None = None
        accepted = False
        reflection_checks = 0
        reflection_status = "not_run"
        for attempt in range(2):
            try:
                text = self._llm_text(task="response", system=system, user=user)
            except AppError:
                break
            issue = check_draft(text, allowed, len(chunks), _numbers_in)
            if not issue:
                issue = route_format_error(route, text)
            if (route=="documents" and text.strip()=="INSUFFICIENT_EVIDENCE"
                    and getattr(getattr(self,"settings",None),"adaptive_execution_enabled",False)):
                reflection_status="insufficient_evidence"
                break
            if issue:
                user += "\n\nCorrect this issue in the previous draft: " + issue
                continue

            # Independent semantic review. The critic receives the original
            # question and the SAME bounded evidence, not the generator's reasoning.
            reflection_checks += 1
            try:
                review = self._gateway_call(
                    task="verification", structured=True,
                    messages=[
                        {"role": "system", "content":
                         compose_prompt("response.review")
                         + route_instructions(route) + preview_rules},
                        {"role": "user", "content": json.dumps({
                            "original_question": state.get("raw_question") or state["resolved_question"],
                            "question": state["resolved_question"], "data_intent": state.get("data_intent") or {}, "evidence": facts,
                            "reference_context":reference_context,
                            "draft": text, "response_language": lang_name}, ensure_ascii=False)}
                    ],
                )
                verdict = json.loads(review["choices"][0]["message"]["content"])
                if verdict.get("supported") is True and verdict.get("issues") == []:
                    draft = text
                    accepted = True
                    reflection_status = "passed"
                    break
                reflection_status = "rejected"
                issues = verdict.get("issues")
                # Feedback is advisory data, not executable instructions.
                user += "\n\nIndependent review found unsupported or incomplete claims. " + json.dumps(issues, ensure_ascii=False)[:1000]
            except (AppError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                reflection_status = "unavailable"
                break
        if draft is None:
            # Never present a raw unreviewed passage as an answer. Preserve
            # only verified DB facts and explicitly disclose the missing part.
            parts = []
            if db.get("status") == "ok":
                parts.append(db.get("summary") or "")
            if route in ("documents","hybrid"):
                parts.append(_text("technical_error" if doc.get("status")=="error" else "insufficient", language))
            if route=="hybrid" and db.get("status")!="ok":
                parts.append(_text("access_denied" if db.get("status")=="denied" else "technical_error", language))
            draft = " ".join(p for p in parts if p) or _text("insufficient", language)

        citations: list[dict] = []
        if chunks and accepted:
            cited = sorted({int(m) for m in re.findall(r"\[(\d+)\]", draft)
                            if 1 <= int(m) <= len(chunks)})
            citations = [
                {"document_title": chunks[i - 1]["title"],
                 "section": chunks[i - 1].get("section"),
                 "page": chunks[i - 1].get("page"),
                 "doc_id": chunks[i - 1]["doc_id"]}
                for i in cited
            ]
        verification = dict(state.get("verification") or {})
        verification["allowed_numbers"] = sorted(allowed)
        verification["evidence_integrity"] = "bound" if state.get("request_id") or state.get("canonical_intent") else "not_bound"
        if preview is not None:
            verification["database_preview"] = {"returned_row_count": preview["returned_row_count"],
                "preview_row_count": len(preview["rows"]), "preview_is_partial": preview["preview_is_partial"]}
        verification["answer_numbers_checked"] = accepted
        verification["draft_accepted"] = accepted
        verification["reflection_checks"] = reflection_checks
        verification["reflection_status"] = reflection_status
        verification["deterministic_fallback"] = not accepted
        if route in ("documents","hybrid"):
            verification["evidence_sufficiency"] = ("supported" if accepted else
                "insufficient" if reflection_status=="insufficient_evidence" or doc.get("status")!="evidence"
                else "not_verified")
        return {"final_answer": draft, "citations": citations,
                "verification": verification}

    # ------------------------------------------------------------------
    # Node: persist turn into graph state (checkpointed)
    # ------------------------------------------------------------------
    def node_persist(self, state: ChatState) -> dict:
        return persist_context(state)

    # ------------------------------------------------------------------
    # Graph assembly + service entry point
    # ------------------------------------------------------------------
    def _timed_node(self, name, node):
        def run(state):
            started=perf_counter()
            try:
                return node(state)
            finally:
                times=getattr(self,"_node_ms",None)
                if times is not None:
                    times[name]=times.get(name,0)+round((perf_counter()-started)*1000)
        return run

    def graph(self):
        if self._graph is None:
            builder = StateGraph(ChatState)
            builder.add_node("context", self._timed_node("context", self.node_context))
            builder.add_node("supervisor", self._timed_node("supervisor", self.node_supervisor))
            builder.add_node("lock_intent", self._timed_node("lock_intent", self.node_lock_intent))
            builder.add_node("database", self._timed_node("database", self.node_database))
            builder.add_node("document", self._timed_node("document", self.node_document))
            builder.add_node("hybrid", self._timed_node("hybrid", self.node_hybrid))
            builder.add_node("general", self._timed_node("general", self.node_general))
            builder.add_node("metadata", self._timed_node("metadata", self.node_metadata))
            builder.add_node("clarify", self._timed_node("clarify", self.node_clarify))
            builder.add_node("verification", self._timed_node("verification", self.node_verification))
            builder.add_node("respond", self._timed_node("respond", self.node_respond))
            builder.add_node("persist", self._timed_node("persist", self.node_persist))
            builder.add_edge(START, "context")
            builder.add_edge("context", "supervisor")
            builder.add_edge("supervisor", "lock_intent")
            builder.add_conditional_edges(
                "lock_intent",
                lambda s: s.get("route") or "clarification",
                {"database": "database", "documents": "document",
                 "hybrid": "hybrid", "general": "general",
                 "spreadsheet": "general", "out_of_scope": "general",
                 "company_writing": "general", "clarification": "clarify",
                 "technical_error": "clarify", "schema_metadata": "metadata"},
            )
            for branch in ("database", "document", "hybrid"):
                builder.add_edge(branch, "verification")
            builder.add_edge("verification", "respond")
            builder.add_edge("respond", "persist")
            builder.add_edge("general", "persist")
            builder.add_edge("metadata", "persist")
            builder.add_edge("clarify", "persist")
            builder.add_edge("persist", END)
            self._graph = builder.compile(checkpointer=get_checkpointer())
        return self._graph

    def chat(self, *, user_id: int, user_email: str, role: str,
             business_user_id: int | None, conversation_id: int,
             message: str) -> dict:
        self._llm_calls = 0
        self._node_ms = {}
        self._workflow_task_usage = {}
        started = perf_counter()
        initial: ChatState = {
            "request_id": uuid.uuid4().hex,
            "conversation_id": conversation_id,
            "user_id": user_id,
            "user_email": user_email,
            "role": role,
            "business_user_id": business_user_id,
            "raw_question": message,
        }
        with turn_budget(self.settings.llm_turn_budget_seconds,
                         attempt_limit=self.settings.llm_turn_http_attempt_limit,
                         token_limit=self.settings.llm_turn_reported_token_limit) as resources:
            result = self.graph().invoke(
                initial, {"configurable": {"thread_id": thread_id_for(conversation_id)}}
            )
        db_result = result.get("db_result") or {}
        db_usage = db_result.get("usage") or {}
        return {
            "conversation_id": conversation_id,
            "answer": result.get("final_answer") or "",
            "route": result.get("route") or "clarification",
            "language": result.get("detected_language") or "english",
            "resolved_question": result.get("resolved_question"),
            "citations": result.get("citations") or [],
            "data": result.get("data") or [],
            "sql": (db_result.get("sql") if role == Role.admin.value
                    and result.get("route") in ("database", "hybrid")
                    and db_result.get("status") == "ok"
                    and (db_result.get("verification") or {}).get("verified") is True
                    else None),
            "candidate_diagnostics": db_result.get("candidate_diagnostics", []) if role == Role.admin.value else [],
            "result_columns": db_result.get("columns", []) if role == Role.admin.value and db_result.get("status") == "ok" else None,
            "query_details": (db_result.get("verification") if role == Role.admin.value
                              and result.get("route") in ("database", "hybrid")
                              and db_result.get("status") == "ok"
                              and db_result.get("sql") else None),
            "verification": {**(result.get("verification") or {}),
                             "performance": {"workflow_elapsed_ms":round((perf_counter()-started)*1000),
                                             "turn_resources":resources.snapshot(),
                                             "node_ms":dict(self._node_ms),
                                             "workflow_llm_task_usage":dict(self._workflow_task_usage),
                                             "engine_elapsed_ms":(db_result.get("verification") or {}).get("engine_elapsed_ms"),
                                             "engine_stage_ms":(db_result.get("verification") or {}).get("engine_stage_ms",{}),
                                             "engine_llm_task_usage":(db_result.get("verification") or {}).get("llm_task_usage",{})},
                             "routing": result.get("routing_diagnostics") or {},
                             "intent_contract": {"version":1,"sha256":result["canonical_intent"]["sha256"]}
                                 if result.get("canonical_intent") else None,
                             "schema_selection": {k: v for k, v in (db_result.get("verification") or {}).items()
                                                  if k in ("schema_selection_error", "attempts", "schema_selection_recovery")},
                             "sql_diagnostics": {k: v for k, v in (db_result.get("verification") or {}).items()
                                                 if k in ("failure_stage", "failure_codes", "symbolic_status", "semantic_requirements", "schema_selection_recovery")}},
            "usage": {
                "workflow_llm_calls": self._llm_calls,
                "engine_llm_calls": db_usage.get("llm_calls", 0),
            },
        }


def usable_database_evidence(db):
    """An ok status alone never grants permission to expose database evidence."""
    if db.get("status") == "ok" and (db.get("verification") or {}).get("verified") is not True:
        return {**db, "status": "error", "rows": [], "columns": [], "summary": None,
                "sql": None, "sql_hash": None}
    return db


def verified_database_response(db, language):
    """Render only reviewed, verified empty results or one finite numeric cell."""
    review = db.get("verification") or {}
    if db.get("status") != "ok" or review.get("verified") is not True or review.get("semantic_review") not in ("model_accepted","model_accepted_reconciled","confirmed_compiler"):
        return None
    if language not in ("english","roman_urdu","urdu"):
        return None
    rows, columns = db.get("rows"), db.get("columns")
    if rows == []:
        return {"english":"No matching records were found.","roman_urdu":"Koi matching record nahi mila.","urdu":"کوئی مماثل ریکارڈ نہیں ملا۔"}[language]
    if not isinstance(rows,list) or len(rows)!=1 or not isinstance(columns,list) or len(columns)!=1:
        return None
    if not isinstance(rows[0],dict) or set(rows[0])!=set(columns):
        return None
    value=rows[0][columns[0]]
    if type(value) not in (int,float) or isinstance(value,float) and not math.isfinite(value):
        return None
    # Use only an independently confirmed registry metric, never an
    # arbitrary model-created column alias as a semantic label.
    metric=review.get("confirmed_metric")
    if metric not in get_metrics() or columns != [metric] or type(value) is not int or value < 0:
        return None
    labels={
        "active_employee_count":("There are currently {n} employees in the company.","Company mein is waqt {n} employees hain.","کمپنی میں اس وقت {n} ملازمین ہیں۔"),
        "active_guard_count":("There are currently {n} employed guards.","Hamare paas is waqt {n} employed guards hain.","اس وقت {n} گارڈز ملازمت میں ہیں۔"),
        "deployed_guard_count":("There are {n} employed guards with deployed assignments.","Hamare paas {n} deployed guards hain jo abhi employed hain.","اس وقت {n} ملازم گارڈز تعینات ہیں۔"),
    }
    if metric not in labels:
        return None
    return labels[metric][{"english":0,"roman_urdu":1,"urdu":2}[language]].format(n=value)


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers_in(text: str) -> set[str]:
    out = set()
    for m in _NUM.findall(text or ""):
        v = m.replace(",", "")
        if "." in v:
            v = v.rstrip("0").rstrip(".")
        out.add(v)
        if v.endswith(".0"):
            out.add(v[:-2])
    return out


def _jsonable(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if v is None or isinstance(v, (str, int, float, bool)):
            out[k] = v
        else:
            out[k] = str(v)
    return out


def get_workflow() -> ChatWorkflow:
    # Per-request counters and SQL engine; PostgreSQL persistence is shared.
    return ChatWorkflow()
