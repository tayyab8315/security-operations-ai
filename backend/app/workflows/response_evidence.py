"""Bounded response evidence and request-local integrity bindings.

Hashes detect accidental state mutation or reuse, not a malicious writer
with the ability to replace both data and hash. They are not access grants.
"""
from __future__ import annotations

import json

from app.workflows.intent_contract import checked_intent, digest


def database_preview(db, *, max_chars=2500):
    """Keep a complete ordered prefix of rows, never cut a JSON value."""
    rows = db.get("rows") or []
    total = len(rows)
    payload = {"returned_row_count": total, "preview_is_partial": bool(rows), "rows": []}

    def serialized(value):
        return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))

    for row in rows:
        candidate = {**payload, "rows": [*payload["rows"], row]}
        candidate["preview_is_partial"] = len(candidate["rows"]) < total
        if len(serialized(candidate)) > max_chars:
            break
        payload = candidate
    return payload


def preview_text(preview):
    return json.dumps(preview, ensure_ascii=False, default=str, separators=(",", ":"))


def visible_numbers(preview, chunks, numbers_in):
    """Only numeric text supplied to the generator is eligible.

    Column aliases, omitted rows and historical turns are not numeric
    evidence. The returned-row count describes the result, not a business
    population total. The independent critic must still check meaning.
    """
    allowed = set()
    if preview is not None:
        allowed.add(str(preview["returned_row_count"]))
        for row in preview["rows"]:
            for value in row.values():
                allowed.update(numbers_in(json.dumps(value, ensure_ascii=False, default=str)))
    for chunk in chunks:
        allowed.update(numbers_in(chunk.get("text") or ""))
    return allowed


def evidence_binding(state, db, doc, data):
    """Bind consumed evidence to the same sealed retrieval intent.

    Include actual rows, summaries, statuses, columns, verified metadata
    and document passages/citation identities. Only the digest is stored
    separately; no raw evidence is copied into the binding.
    """
    checked_intent(state)
    db_fields = {key: db.get(key) for key in (
        "status", "rows", "columns", "summary", "error", "sql", "sql_hash", "verification")}
    doc_fields = {key: doc.get(key) for key in ("status", "chunks", "query_used")}
    return {"version": 1, "sha256": digest({
        "intent": state["canonical_intent"]["sha256"],
        "database": db_fields, "documents": doc_fields, "data": data,
    })}


def check_evidence_binding(state, db, doc, data):
    try:
        return state.get("evidence_binding") == evidence_binding(state, db, doc, data)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False
