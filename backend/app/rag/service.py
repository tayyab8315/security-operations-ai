"""Grounded answer generation over hybrid retrieval (Phase 4).

The LLM sees ONLY the retrieved chunks (already permission-filtered inside
Qdrant). Citations are built from chunk payloads — never invented by the
model; [n] markers in the answer select which retrieved chunks are cited.
If retrieval is empty, or the best dense score is below the configured
floor, the result is an explicit insufficient-evidence response with NO
generated answer.
"""
from __future__ import annotations

import re
import json
from app.llm.prompt_registry import compose_prompt
from app.core.errors import AppError
from app.rag.ranking import rerank, merge_candidates

from app.core.config import get_settings
from app.llm.gateway import OpenRouterGateway
from app.rag import store as rag_store

_MARKER = re.compile(r"\[(\d+)\]")

SYSTEM_PROMPT = compose_prompt("rag.answer")


def retrieve(*, query: str, user_id: int, role: str, top_k: int | None = None, gateway_call=None) -> list[dict]:
    client = rag_store.get_client()
    settings = get_settings()
    limit = top_k if top_k is not None else settings.rag_top_k
    if type(limit) is not int or not 1<=limit<=30:
        raise ValueError("Invalid retrieval limit")
    pool = max(limit, min(settings.rag_candidate_k, limit * 3))
    def search(q):
        return rag_store.hybrid_search(
            client, query=q, user_id=user_id, role=role, top_k=pool
        )
    original = search(query)
    if getattr(settings, "rag_evidence_recovery_enabled", False):
        from app.rag.access import authorized_candidates
        from app.rag.recovery import recover_evidence
        call = gateway_call or OpenRouterGateway().chat
        expanded_pool = min(100, max(pool * 2, settings.rag_candidate_k))
        return recover_evidence(query, original,
            search=lambda q: rag_store.hybrid_search(client, query=q, user_id=user_id,
                role=role, top_k=expanded_pool, candidate_k=expanded_pool),
            authorize=lambda rows: authorized_candidates(rows, user_id=user_id, role=role),
            call=call, limit=limit, min_dense=settings.rag_min_dense_score)
    candidates = original
    best = max((r.get("dense_score") or 0.0 for r in original), default=0.0)
    if settings.rag_adaptive_enabled and best < settings.rag_min_dense_score:
        try:
            call = gateway_call or OpenRouterGateway().chat
            body = call(
                task="rag", structured=True,
                messages=[
                    {"role": "system", "content": compose_prompt("rag.query_rewrite")},
                    {"role": "user", "content": query},
                ],
            )
            rewritten = json.loads(body["choices"][0]["message"]["content"]).get("query")
            if isinstance(rewritten, str) and 0 < len(rewritten.strip()) <= 2000 and rewritten.strip() != query.strip():
                candidates = merge_candidates(original, search(rewritten.strip()))
        except (AppError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass
    return rerank(query, candidates, limit)


def answer_question(*, query: str, user_id: int, role: str) -> dict:
    from app.llm.budget import turn_budget
    settings = get_settings()
    with turn_budget(settings.llm_turn_budget_seconds,
                     attempt_limit=settings.llm_turn_http_attempt_limit,
                     token_limit=settings.llm_turn_reported_token_limit):
        return _answer_question(query=query, user_id=user_id, role=role)


def _answer_question(*, query: str, user_id: int, role: str) -> dict:
    settings = get_settings()
    results = retrieve(query=query, user_id=user_id, role=role)
    if not results:
        return {"status": "insufficient_evidence", "answer": None,
                "citations": [], "chunks": []}
    best_dense = max((r["dense_score"] or 0.0) for r in results)
    if best_dense < settings.rag_min_dense_score:
        return {"status": "insufficient_evidence", "answer": None,
                "citations": [], "chunks": results}

    context = "\n\n".join(
        f"[{i}] (Document: {r['title']}; Section: {r['section'] or '-'}; "
        f"Page: {r['page'] if r['page'] is not None else '-'})\n{r['text']}"
        for i, r in enumerate(results, start=1)
    )
    gateway = OpenRouterGateway()
    body = gateway.chat(
        task="rag",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Context passages:\n{context}\n\nQuestion: {query}"},
        ],
    )
    text = body["choices"][0]["message"]["content"].strip()
    if "INSUFFICIENT_EVIDENCE" in text:
        return {"status": "insufficient_evidence", "answer": None,
                "citations": [], "chunks": results}

    cited_idx = sorted({int(m) for m in _MARKER.findall(text) if 1 <= int(m) <= len(results)})
    markers = [int(m) for m in _MARKER.findall(text)]
    if not cited_idx or any(not 1 <= n <= len(results) for n in markers):
        return {"status": "insufficient_evidence", "answer": None,
                "citations": [], "chunks": results}
    # An in-range citation is not proof of support. Independently review
    # against the same authorized passages, not external facts or history.
    from pydantic import BaseModel, ConfigDict, StrictBool
    from app.llm.structured import decide, DecisionFailure
    class Verdict(BaseModel):
        model_config=ConfigDict(extra="forbid")
        supported: StrictBool
        issues: list[str]
    try:
        verdict=decide(call=lambda messages: gateway.chat(task="verification",structured=True,messages=messages),
            model=Verdict,stage="document_answer_review",messages=[
                {"role":"system","content":compose_prompt("rag.evidence_review")},
                {"role":"user","content":json.dumps({"question":query,"passages":context,"draft":text},ensure_ascii=False)}]).value
        if verdict.supported is not True or verdict.issues:
            raise ValueError("Unsupported document answer")
    except (DecisionFailure,ValueError):
        return {"status":"insufficient_evidence","answer":None,"citations":[],"chunks":results}
    citations = [
        {"document_title": results[i - 1]["title"],
         "section": results[i - 1]["section"],
         "page": results[i - 1]["page"],
         "doc_id": results[i - 1]["doc_id"]}
        for i in cited_idx
    ]
    return {"status": "answered", "answer": text, "citations": citations, "chunks": results}
