"""Phase 4 REAL corpus retrieval eval.

The corpus is the owner's real company policy PDFs (scanned, OCR'd with
Tesseract). The documents themselves live only in gitignored storage;
this file contains only QUESTIONS and expected document/page labels —
ground truth verified by reading the OCR text page by page.

Skips automatically when the real corpus is not ingested in the app DB
(e.g. a fresh CI database).
"""
from __future__ import annotations

import pytest

from app.database.models import Document
from app.database.session import get_session_factory
from app.rag import store as rag_store

# filename fragment -> questions: (question, expected page)
REAL_EVAL = [
    ("Gratuity_Policy", [
        ("How many days of wages are paid as gratuity for every completed year of service?", 4),
        ("For what period of service is no gratuity payable to a workman?", 4),
    ]),
    ("Retirement_Policy", [
        ("What is the normal retirement age for male and female employees?", 2),
        ("What retirement gift does an employee with five years of service receive?", 2),
    ]),
    ("Mobile_Phone_Policy", [
        ("Who is eligible for a company provided mobile facility?", 2),
    ]),
    ("GATE_PASSES", [
        ("What are the types of inward gate passes?", 2),
    ]),
    ("Separation_and_Final_Settlment", [
        ("Within how many hours must a resignation be forwarded to the Plant Head?", 2),
    ]),
    ("Salary_Disbursement", [
        ("When are salaries disbursed each month and through what method?", 2),
    ]),
    ("Capability_Building", [
        ("Under whom is training a central function for AM and above?", 2),
    ]),
    ("Hiring_Authority_Matrix", [
        ("What does the Hiring Authority Matrix define?", 2),
    ]),
]


@pytest.fixture(scope="module")
def corpus_docs():
    session = get_session_factory()()
    try:
        docs = session.query(Document).filter(Document.status == "indexed").all()
        by_fragment = {}
        for fragment, _ in REAL_EVAL:
            match = [d for d in docs if fragment.lower() in d.filename.lower()]
            if match:
                by_fragment[fragment] = match[0]
        if len(by_fragment) < len(REAL_EVAL):
            pytest.skip("real corpus not fully ingested in this database")
        return by_fragment
    finally:
        session.close()


@pytest.fixture(scope="module")
def admin_id(corpus_docs):
    return corpus_docs["Gratuity_Policy"].owner_id


def test_real_corpus_retrieval_eval(corpus_docs, admin_id):
    hits = 0
    total = 0
    details = []
    for fragment, questions in REAL_EVAL:
        expected_id = corpus_docs[fragment].id
        for question, page in questions:
            total += 1
            results = rag_store.hybrid_search(
                rag_store.get_client(), query=question,
                user_id=admin_id, role="admin", top_k=3)
            ok = any(r["doc_id"] == expected_id and r["page"] == page for r in results)
            hits += ok
            details.append((question, ok, [(r["doc_id"], r["page"]) for r in results]))
    print(f"\nREAL CORPUS RETRIEVAL EVAL: {hits}/{total}")
    for q, ok, got in details:
        print(("HIT " if ok else "MISS"), q, "->", got)
    assert hits >= 8, f"real-corpus hit rate too low: {hits}/{total} {details}"


def test_real_corpus_grounded_answer(client, corpus_docs, admin_credentials):
    resp = client.post("/api/auth/login", json={
        "email": admin_credentials["email"], "password": admin_credentials["password"]})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    resp = client.post("/api/documents/query",
                       headers={"Authorization": f"Bearer {token}"},
                       json={"question": "What is the normal retirement age for male and female employees?"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "answered", body
    assert "60" in body["answer"] and "55" in body["answer"], body["answer"]
    assert any("Retirement" in c["document_title"] for c in body["citations"]), body["citations"]
