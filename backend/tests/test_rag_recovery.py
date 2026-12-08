"""Offline bounded document retrieval recovery tests."""
import json
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.rag.recovery import recover_evidence


def row(point, text, dense=.9):
    return {"point_id": point, "doc_id": 1, "chunk_id": point,
            "title": "Policy", "text": text, "dense_score": dense, "rrf_score": .03}


def gateway(values, calls):
    answers = iter(values)
    def call(**kwargs):
        calls.append(kwargs)
        value = next(answers)
        if isinstance(value, Exception):
            raise value
        return {"choices": [{"message": {"content": json.dumps(value)}}]}
    return call


def test_high_score_irrelevant_passage_triggers_one_recovery():
    calls, searches = [], []
    original = [row(1, "Parking policy")]
    recovered = row(2, "Annual leave entitlement is 14 days.")
    def search(query):
        searches.append(query)
        return [recovered]
    results = recover_evidence("Annual leave entitlement?", original, search=search,
        authorize=lambda rows: rows, call=gateway([
            {"sufficient": False}, {"query": "annual leave entitlement"}, {"sufficient": True}], calls),
        limit=2, min_dense=.22)
    assert searches == ["annual leave entitlement"]
    assert [c["task"] for c in calls] == ["verification", "rag", "verification"]
    assert results[0]["point_id"] == 2
    assert json.loads(calls[-1]["messages"][-1]["content"])["question"] == "Annual leave entitlement?"


def test_sufficient_initial_evidence_does_not_expand():
    calls = []
    result = recover_evidence("Leave?", [row(1, "Leave is 14 days.")],
        search=lambda _: pytest.fail("Unnecessary search"), authorize=lambda rows: rows,
        call=gateway([{"sufficient": True}], calls), limit=5, min_dense=.22)
    assert len(result) == len(calls) == 1


def test_recovery_rechecks_authorization_and_stops_after_insufficiency():
    calls, searches = [], []
    def search(query):
        searches.append(query)
        return [row(2, "PRIVATE evidence"), row(3, "Other policy")]
    result = recover_evidence("Leave?", [row(1, "Parking")], search=search,
        authorize=lambda rows: [r for r in rows if r["point_id"] != 2],
        call=gateway([{"sufficient": False}, {"query": "Leave policy"}, {"sufficient": False}], calls),
        limit=5, min_dense=.22)
    assert result == [] and len(searches) == 1 and len(calls) == 3
    assert all("PRIVATE evidence" not in c["messages"][-1]["content"] for c in calls)


def test_low_score_recovery_uses_original_when_rewrite_is_invalid():
    calls, searches = [], []
    def search(query):
        searches.append(query)
        return [row(2, "Leave 14 days.")]
    result = recover_evidence("Leave?", [row(1, "Parking", .1)], search=search,
        authorize=lambda rows: rows, call=gateway([{}, {}, {"sufficient": True}], calls),
        limit=2, min_dense=.22)
    assert searches == ["Leave?"]
    assert len(result) == 2 and len(calls) == 3


def test_assessment_provider_failure_does_not_expand():
    calls = []
    with pytest.raises(AppError):
        recover_evidence("Leave?", [row(1, "Leave policy")],
            search=lambda _: pytest.fail("Provider failure must not trigger search"),
            authorize=lambda rows: rows, call=gateway([AppError("unavailable")], calls),
            limit=5, min_dense=.22)
    assert len(calls) == 1


def test_revocation_after_assessment_discards_accepted_evidence():
    checks, calls = [], []
    def authorize(rows):
        checks.append(rows)
        return rows if len(checks) == 1 else []
    assert recover_evidence("Leave?", [row(1, "Leave 14 days.")],
        search=lambda _: pytest.fail("No expansion after revocation"), authorize=authorize,
        call=gateway([{"sufficient": True}], calls), limit=5, min_dense=.22) == []


def test_shared_retrieval_recovery_keeps_principal_and_bounds_pool(monkeypatch):
    from app.rag import service, access
    settings = SimpleNamespace(rag_top_k=2, rag_candidate_k=30, rag_min_dense_score=.22,
                               rag_evidence_recovery_enabled=True)
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    monkeypatch.setattr(service.rag_store, "get_client", lambda: object())
    searches, authorizations, calls = [], [], []
    def search(client, **kwargs):
        searches.append(kwargs)
        return [row(len(searches), "Policy")]
    def authorize(rows, **kwargs):
        authorizations.append(kwargs)
        return rows
    monkeypatch.setattr(service.rag_store, "hybrid_search", search)
    monkeypatch.setattr(access, "authorized_candidates", authorize)
    result = service.retrieve(query="Leave?", user_id=7, role="guard",
        gateway_call=gateway([{"sufficient": False}, {"query": "Leave policy"}, {"sufficient": True}], calls))
    assert len(result) == 2 and len(searches) == 2
    assert all(s["user_id"] == 7 and s["role"] == "guard" for s in searches)
    assert all(s == {"user_id": 7, "role": "guard"} for s in authorizations)
    assert searches[0]["top_k"] == 6 and searches[1]["top_k"] == 30
    assert searches[1]["candidate_k"] == 30
