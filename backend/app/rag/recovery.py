"""Bounded, permission-preserving retrieval recovery shared by RAG callers."""
from __future__ import annotations

import json
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

from app.core.errors import AppError
from app.llm.structured import decide, DecisionFailure
from app.llm.prompt_registry import compose_prompt
from app.rag.ranking import merge_candidates, rerank


class EvidenceSufficiency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sufficient: StrictBool


class SearchRewrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: StrictStr = Field(min_length=1, max_length=2000)


def recover_evidence(query, original, *, search, authorize, call, limit, min_dense):
    """One optional expansion, at most two sufficiency decisions.

    Search is bound to the same server-side principal by the caller.
    Never use the model's output as a document ID, filter or access grant.
    Each decision has the normal bounded structured-output repair.
    """
    def decision(prompt_id, payload, model, task):
        try:
            return decide(call=lambda messages: call(task=task, structured=True, messages=messages),
                messages=[{"role": "system", "content": compose_prompt(prompt_id)},
                          {"role": "user", "content": payload}],
                model=model, stage=prompt_id).value
        except DecisionFailure as exc:
            if exc.category == "provider_error":
                raise AppError("Document evidence assessment unavailable.") from None
            return None

    def assess(rows):
        if not rows or max((row.get("dense_score") or 0.0 for row in rows), default=0.0) < min_dense:
            return False
        payload = json.dumps({"question": query, "passages": [
            {"title": row.get("title"), "section": row.get("section"), "page": row.get("page"),
             "text": row["text"]} for row in rows]}, ensure_ascii=False)
        verdict = decision("rag.evidence_sufficiency", payload, EvidenceSufficiency, "verification")
        return verdict is not None and verdict.sufficient is True

    def stable(rows):
        # Recheck authoritative permissions after the model call. If a
        # candidate was revoked or its citation metadata changed, the
        # accepted assessment cannot authorize a different evidence set.
        return rows if authorize(rows) == rows else []

    first = rerank(query, authorize(original), limit)
    if assess(first):
        return stable(first)
    rewritten = decision("rag.query_rewrite", query, SearchRewrite, "rag")
    expanded_query = rewritten.query.strip() if rewritten is not None else query
    # A same-query expansion is still useful when more candidates were
    # outside the original pool. The original question remains the rank
    # and sufficiency target, not the rewritten search string.
    expanded = search(expanded_query or query)
    merged = authorize(merge_candidates(original, expanded))
    second = rerank(query, merged, limit)
    return stable(second) if assess(second) else []
