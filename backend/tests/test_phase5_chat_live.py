"""Phase 5 LIVE chat tests: multi-turn acceptance sequence, hybrid
questions, Roman Urdu (database + the Phase 4 document-retrieval fix),
general route, and restart persistence.

Ground truth is computed with hand-written reference SQL against
a_ashfaque_dev. These tests make real OpenRouter calls (free tier) and
are meant to be run in ONE batched pytest invocation.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.business import get_business_engine
from app.main import create_app

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "phase4"
STATE: dict = {}


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def admin_token(client, admin_credentials):
    resp = client.post("/api/auth/login", json={
        "email": admin_credentials["email"],
        "password": admin_credentials["password"]})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def fixture_corpus(client, admin_token):
    """Ensure the Phase 4 fixture documents exist (uploads are dedup'd)."""
    ids = {}
    for key, name, roles in (
        ("attendance", "attendance_policy_fixture.pdf", None),
        ("leave", "leave_policy_fixture.docx", None),
        ("payroll", "payroll_contacts_fixture.md", "admin"),
    ):
        data = {}
        if roles:
            data["allowed_roles"] = roles
        with open(FIXTURES / name, "rb") as fh:
            resp = client.post("/api/documents/upload", headers=_auth(admin_token),
                               files={"file": (name, fh)}, data=data)
        assert resp.status_code == 200, resp.text
        ids[key] = resp.json()["id"]
    return ids


def _ref_scalar(sql: str):
    with get_business_engine().connect() as conn:
        return conn.execute(text(sql)).scalar()


def _chat(client, token, message, conversation_id=None):
    payload = {"message": message}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    resp = client.post("/api/chat", headers=_auth(token), json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _data_blob(body) -> str:
    return json.dumps(body.get("data") or [], default=str)


# ---------------------------------------------------------------------------
# Multi-turn acceptance sequence (one conversation, spec §9 adapted)
# ---------------------------------------------------------------------------
def test_turn1_deployed_count(client, admin_token):
    expected = _ref_scalar(
        "SELECT COUNT(DISTINCT sa.user_id) FROM shift_assignments sa "
        "JOIN users u ON u.user_id = sa.user_id "
        "WHERE sa.status = 'deployed' AND u.status = 1")
    assert expected == 1
    body = _chat(client, admin_token, "How many security guards are deployed?")
    STATE["conv"] = body["conversation_id"]
    print("\nTURN1:", body["route"], body["answer"][:200], body["data"])
    assert body["route"] == "database", body
    assert str(expected) in _data_blob(body), body
    assert str(expected) in body["answer"], body


def test_turn2_followup_active(client, admin_token):
    body = _chat(client, admin_token, "How many of them are active?",
                 STATE["conv"])
    print("\nTURN2:", body["route"], body.get("resolved_question"), body["data"])
    assert body["route"] == "database", body
    assert "1" in _data_blob(body), body


def test_turn3_followup_site(client, admin_token):
    site = _ref_scalar(
        "SELECT s.name FROM shift_assignments sa "
        "JOIN users u ON u.user_id = sa.user_id "
        "JOIN shifts sh ON sh.shift_id = sa.shift_id "
        "JOIN sites s ON s.site_id = sh.site_id "
        "WHERE sa.status = 'deployed' AND u.status = 1 LIMIT 1")
    body = _chat(client, admin_token, "Which site is he deployed at?",
                 STATE["conv"])
    print("\nTURN3:", body["route"], body.get("resolved_question"), body["data"])
    assert body["route"] == "database", body
    assert site in _data_blob(body) or site in body["answer"], body


def test_turn4_entity_swap_guard_two(client, admin_token):
    body = _chat(client, admin_token, "What about Guard Two?", STATE["conv"])
    print("\nTURN4:", body["route"], body.get("resolved_question"), body["data"])
    assert body["route"] == "database", body
    rows = body.get("data") or []
    has_zero_status = any(
        isinstance(r, dict) and any(
            k.lower().endswith("status") and str(v) == "0" for k, v in r.items())
        for r in rows)
    ans = body["answer"].lower()
    assert has_zero_status or "left" in ans or "inactive" in ans \
        or "no longer" in ans, body


def test_turn5_policy_followup_switches_route(client, admin_token):
    body = _chat(client, admin_token,
                 "And what does the policy say about employees who leave?",
                 STATE["conv"])
    print("\nTURN5:", body["route"], body["citations"])
    assert body["route"] in ("documents", "hybrid"), body
    assert any("separation" in (c.get("document_title") or "").lower()
               for c in body["citations"]), body


# ---------------------------------------------------------------------------
# Hybrid: database count + document evidence in one answer
# ---------------------------------------------------------------------------
def test_hybrid_left_count_and_separation_policy(client, admin_token):
    expected_left = _ref_scalar("SELECT COUNT(*) FROM users WHERE status = 0")
    assert expected_left == 1
    body = _chat(
        client, admin_token,
        "How many employees have left the company, and what does the "
        "separation policy say about final settlement?")
    print("\nHYBRID:", body["route"], body["answer"][:300], body["citations"])
    assert body["route"] == "hybrid", body
    assert str(expected_left) in _data_blob(body) or str(expected_left) in body["answer"], body
    assert any("separation" in (c.get("document_title") or "").lower()
               for c in body["citations"]), body


# ---------------------------------------------------------------------------
# Roman Urdu
# ---------------------------------------------------------------------------
def test_roman_urdu_database_question(client, admin_token):
    body = _chat(client, admin_token, "kitne guards deployed hain?")
    print("\nRU-DB:", body["route"], body["language"], body["data"])
    assert body["route"] == "database", body
    assert body["language"] == "roman_urdu", body
    assert "1" in _data_blob(body), body


def test_roman_urdu_document_question_now_retrieves(client, admin_token,
                                                    fixture_corpus):
    """The exact question that MISSED in the Phase 4 fixture eval
    ('Salana chutti kitne din milti hai?') must now hit the Leave Policy
    via the English-expansion retrieval path."""
    body = _chat(client, admin_token, "Salana chutti kitne din milti hai?")
    print("\nRU-DOC:", body["route"], body["citations"], body["answer"][:200])
    assert body["route"] == "documents", body
    assert any((c.get("document_title") or "").lower().startswith("leave policy")
               for c in body["citations"]), body
    assert "14" in body["answer"], body


# ---------------------------------------------------------------------------
# General route (live, no patches)
# ---------------------------------------------------------------------------
def test_general_greeting_live(client, admin_token):
    body = _chat(client, admin_token, "Assalam-o-Alaikum, tum kya kar sakte ho?")
    print("\nGENERAL:", body["route"], body["answer"][:150])
    assert body["route"] == "general", body
    assert body["data"] == [], body


# ---------------------------------------------------------------------------
# Persistence across an app restart (new TestClient / new app instance;
# state lives in PostgreSQL checkpoints + message log)
# ---------------------------------------------------------------------------
def test_persistence_across_app_restart(client, admin_token):
    first = _chat(client, admin_token, "How many security guards are deployed?")
    conv_id = first["conversation_id"]

    client2 = TestClient(create_app())
    msgs = client2.get(f"/api/chat/conversations/{conv_id}/messages",
                       headers=_auth(admin_token))
    assert msgs.status_code == 200, msgs.text
    assert len(msgs.json()["messages"]) >= 2, msgs.json()

    follow = _chat(client2, admin_token, "How many of them are active?", conv_id)
    print("\nPERSIST:", follow["route"], follow.get("resolved_question"),
          follow["data"])
    assert follow["route"] == "database", follow
    assert "1" in _data_blob(follow), follow

    lst = client2.get("/api/chat/conversations", headers=_auth(admin_token))
    assert any(c["id"] == conv_id for c in lst.json()["conversations"]), lst.json()
