"""POST /api/query end-to-end tests (JWT, audit, guard row-scoping).

The guard tests make real LLM calls (free tier). The invoice-denial test
is deterministic: invoice tables are outside the guard role's group, so
the engine denies before any LLM call.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.auth.security import hash_password
from app.database.models import Role, UserApp

GUARD_EMAIL = "phase3.guard@test.local"
GUARD_PASSWORD = "Phase3-Guard-Test-Pass-1"


@pytest.fixture(scope="module")
def guard_token(client):
    from app.database.session import get_session_factory

    session = get_session_factory()()
    try:
        existing = session.query(UserApp).filter(UserApp.email == GUARD_EMAIL).one_or_none()
        if existing is None:
            session.add(
                UserApp(
                    email=GUARD_EMAIL,
                    password_hash=hash_password(GUARD_PASSWORD),
                    role=Role.guard,
                    business_user_id=3,  # Guard One in the business database
                    is_active=True,
                )
            )
            session.commit()
    finally:
        session.close()
    resp = client.post(
        "/api/auth/login", json={"email": GUARD_EMAIL, "password": GUARD_PASSWORD}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_query_requires_jwt(client):
    assert client.post("/api/query", json={"question": "How many sites?"}).status_code == 401


def test_admin_query_end_to_end(client, admin_credentials, db_session):
    login = client.post(
        "/api/auth/login",
        json={"email": admin_credentials["email"], "password": admin_credentials["password"]},
    )
    token = login.json()["access_token"]
    before = db_session.execute(
        text("SELECT COUNT(*) FROM audit_log WHERE action = 'query.ask'")
    ).scalar_one()
    resp = client.post(
        "/api/query",
        json={"question": "How many sites are there?"},
        headers=_auth(token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok", body
    assert body["answer_data"] and list(body["answer_data"][0].values())[0] == 3
    assert body["sql"] and "sites" in body["sql"].lower()
    db_session.expire_all()
    after = db_session.execute(
        text("SELECT COUNT(*) FROM audit_log WHERE action = 'query.ask'")
    ).scalar_one()
    assert after == before + 1


def test_guard_own_leave_balance_scoped(client, guard_token):
    resp = client.post(
        "/api/query",
        json={"question": "What is my annual leave balance?"},
        headers=_auth(guard_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok", body
    values = [v for row in body["answer_data"] for v in row.values()]
    assert 14 in values or 14.0 in values, body


def test_guard_invoice_question_denied_without_llm(client, guard_token):
    resp = client.post(
        "/api/query",
        json={"question": "What is the total amount of all invoices?"},
        headers=_auth(guard_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "denied", body
    assert body["usage"].get("llm_calls", 0) == 0
