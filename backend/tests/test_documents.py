"""Phase 4 document RAG tests: ingestion, retrieval eval (fixtures),
permissions at retrieval level, deletion, upload validation.

Fixtures are SYNTHETIC test documents (see fixtures/phase4). The grounded
answer test makes ONE real LLM call. Retrieval eval questions are also
used by test_real_corpus_eval.py patterns but with fixture ground truth.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.auth.security import hash_password
from app.database.models import Role, UserApp

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "phase4"
GUARD_EMAIL = "phase4.guard@test.local"
GUARD_PASSWORD = "phase4-" + "guard-pass-123"


@pytest.fixture(scope="module")
def guard_token(client):
    from app.database.session import get_session_factory

    session = get_session_factory()()
    try:
        existing = session.query(UserApp).filter(UserApp.email == GUARD_EMAIL).one_or_none()
        if existing is None:
            session.add(UserApp(email=GUARD_EMAIL, password_hash=hash_password(GUARD_PASSWORD),
                                role=Role.guard, is_active=True))
            session.commit()
    finally:
        session.close()
    resp = client.post("/api/auth/login", json={"email": GUARD_EMAIL, "password": GUARD_PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _admin_token(client, admin_credentials):
    resp = client.post("/api/auth/login", json={
        "email": admin_credentials["email"], "password": admin_credentials["password"]})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def admin_token(client, admin_credentials):
    return _admin_token(client, admin_credentials)


def _upload(client, token, path: Path, roles: str | None = None):
    data = {}
    if roles:
        data["allowed_roles"] = roles
    with open(path, "rb") as fh:
        resp = client.post("/api/documents/upload", headers=_auth(token),
                           files={"file": (path.name, fh)}, data=data)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture(scope="module")
def corpus(client, admin_token):
    """Upload the three fixture documents as admin (payroll = admin-only)."""
    docs = {}
    docs["attendance"] = _upload(client, admin_token, FIXTURES / "attendance_policy_fixture.pdf")
    docs["leave"] = _upload(client, admin_token, FIXTURES / "leave_policy_fixture.docx")
    docs["payroll"] = _upload(client, admin_token, FIXTURES / "payroll_contacts_fixture.md",
                              roles="admin")
    return docs


def test_upload_parsed_and_indexed(corpus):
    for key in ("attendance", "leave", "payroll"):
        assert corpus[key]["status"] == "indexed", corpus[key]
        assert corpus[key]["chunk_count"] > 0, corpus[key]


def test_upload_duplicate_returns_existing(client, admin_token, corpus):
    again = _upload(client, admin_token, FIXTURES / "attendance_policy_fixture.pdf")
    assert again["id"] == corpus["attendance"]["id"]


def test_upload_bad_extension_rejected(client, admin_token):
    resp = client.post("/api/documents/upload", headers=_auth(admin_token),
                       files={"file": ("evil.exe", b"MZ fake")})
    assert resp.status_code == 400, resp.text


def test_upload_oversize_rejected(client, admin_token):
    big = b"x" * (21 * 1024 * 1024)
    resp = client.post("/api/documents/upload", headers=_auth(admin_token),
                       files={"file": ("big.txt", big)})
    assert resp.status_code == 400, resp.text


# (question, expected doc key, expected section substring)
EVAL_QUESTIONS = [
    ("How many minutes before the shift start must guards clock in?", "attendance", "Clock-In"),
    ("What happens if a guard is late more than three times in a month?", "attendance", "Late Arrival"),
    ("How many days of annual leave do employees get?", "leave", "Annual Leave"),
    ("How many sick leave days are employees entitled to?", "leave", "Sick Leave"),
    ("Who approves leave requests?", "leave", "Leave Approval"),
    ("What are the rules for swapping a shift?", "attendance", "Shift Swap"),
    ("Salana chutti kitne din milti hai?", "leave", "Annual Leave"),
    ("What is the payroll escalation contact phone number?", "payroll", "Escalation"),
]


def test_retrieval_eval_fixtures(client, admin_token, corpus):
    from app.rag import store as rag_store

    admin = _admin_user(client, admin_token)
    hits = 0
    details = []
    for question, doc_key, section in EVAL_QUESTIONS:
        results = rag_store.hybrid_search(
            rag_store.get_client(), query=question,
            user_id=admin.id, role="admin", top_k=3)
        expected_id = corpus[doc_key]["id"]
        ok = any(r["doc_id"] == expected_id and section.lower() in (r["section"] or "").lower()
                 for r in results)
        hits += ok
        details.append((question, ok, [(r["doc_id"], r["section"]) for r in results]))
    print("\nRETRIEVAL EVAL (fixtures):", hits, "/", len(EVAL_QUESTIONS))
    for q, ok, got in details:
        print(("HIT " if ok else "MISS"), q, "->", got)
    assert hits >= 6, f"retrieval hit rate too low: {hits}/{len(EVAL_QUESTIONS)} {details}"


def _admin_user(client, admin_token):
    resp = client.get("/api/auth/me", headers=_auth(admin_token))
    assert resp.status_code == 200
    me = resp.json()

    class _U:
        pass

    u = _U()
    u.id = me["id"]
    return u


def test_grounded_answer_with_citation(client, admin_token, corpus):
    resp = client.post("/api/documents/query", headers=_auth(admin_token), json={
        "question": "How many minutes before the shift start must guards clock in?"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "answered", body
    assert "15" in body["answer"], body["answer"]
    assert any(c["document_title"].lower().startswith("attendance policy")
               for c in body["citations"]), body["citations"]


def test_permission_guard_cannot_retrieve_admin_doc(client, guard_token, corpus):
    from app.rag import store as rag_store

    me = client.get("/api/auth/me", headers=_auth(guard_token)).json()
    results = rag_store.hybrid_search(
        rag_store.get_client(),
        query="payroll escalation contact phone number Zara Testerman",
        user_id=me["id"], role="guard", top_k=5)
    payroll_id = corpus["payroll"]["id"]
    assert all(r["doc_id"] != payroll_id for r in results), results
    # And through the API the guard must not receive the fictional number.
    resp = client.post("/api/documents/query", headers=_auth(guard_token), json={
        "question": "What is the payroll escalation contact phone number?"})
    assert resp.status_code == 200, resp.text
    assert "555-0134" not in (resp.json().get("answer") or ""), resp.json()


def test_delete_removes_from_retrieval(client, admin_token):
    doc = _upload(client, admin_token, FIXTURES / "payroll_contacts_fixture.md",
                  roles="admin")
    # Same content already uploaded in corpus fixture under a different title?
    # Dedup is per owner+sha, so this returns the corpus doc id. Use a fresh
    # unique doc instead:
    unique = FIXTURES / "payroll_contacts_fixture.md"
    data = unique.read_bytes() + b"\nUnique deletion probe line ZXQW-987.\n"
    resp = client.post("/api/documents/upload", headers=_auth(admin_token),
                       files={"file": ("deletion_probe_fixture.md", data)},
                       data={"allowed_roles": "admin"})
    assert resp.status_code == 200, resp.text
    probe = resp.json()
    assert probe["status"] == "indexed"

    from app.rag import store as rag_store

    me = client.get("/api/auth/me", headers=_auth(admin_token)).json()
    before = rag_store.hybrid_search(rag_store.get_client(), query="deletion probe ZXQW-987",
                                     user_id=me["id"], role="admin", top_k=5)
    assert any(r["doc_id"] == probe["id"] for r in before), before

    resp = client.delete(f"/api/documents/{probe['id']}", headers=_auth(admin_token))
    assert resp.status_code == 200, resp.text

    after = rag_store.hybrid_search(rag_store.get_client(), query="deletion probe ZXQW-987",
                                    user_id=me["id"], role="admin", top_k=5)
    assert all(r["doc_id"] != probe["id"] for r in after), after
