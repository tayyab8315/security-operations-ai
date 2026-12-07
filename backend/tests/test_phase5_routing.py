"""Phase 5 routing unit tests — NO live LLM calls.

The Text-to-SQL engine, the RAG retriever and the OpenRouter gateway are
replaced with counting fakes (monkeypatched at class/module level), so
these tests exercise the supervisor's mocked semantic routing and that the
general/clarification routes make ZERO database/document calls.
"""
from __future__ import annotations

import json
import pytest

from app.llm.gateway import OpenRouterGateway
from app.rag import service as rag_service
from app.text_to_sql.engine import QueryOutcome, TextToSQLEngine


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def admin_token(client, admin_credentials):
    resp = client.post("/api/auth/login", json={
        "email": admin_credentials["email"],
        "password": admin_credentials["password"]})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture()
def counters(monkeypatch):
    calls = {"engine": 0, "rag": 0, "gateway": 0}

    def fake_ask(self, question, *, role, business_user_id=None, **kwargs):
        calls["engine"] += 1
        return QueryOutcome(
            status="ok", question=question,
            plan={"intent": "count"}, sql="SELECT 1",
            rows=[{"n": 1}], columns=["n"],
            verification={"verified": True, "checks": []},
            summary="Result: n = 1.", model="fake", usage={"llm_calls": 0},
        )

    def fake_retrieve(*, query, user_id, role, top_k=None, gateway_call=None):
        calls["rag"] += 1
        return [{
            "doc_id": 999, "title": "Leave Policy Fixture",
            "section": "Annual Leave", "page": 1,
            "text": "Employees get 14 days of annual leave per year.",
            "dense_score": 0.9, "rrf_score": 1.0,
        }]

    def fake_chat(self, *, task, messages, structured=False, temperature=0.0):
        calls["gateway"] += 1
        user_content = messages[-1]["content"] if messages else ""
        if task in ("routing", "verification") and structured and "original_question" in user_content and "Classify intent for a specialized" in messages[0]["content"]:
            question = json.loads(user_content)["original_question"].lower()
            if "alaikum" in question:
                content = json.dumps({"route": "general", "social_act": "greeting_and_capabilities", "language": "roman_urdu"})
            elif "aur uska" in question:
                content = json.dumps({"route": "clarification", "is_follow_up": True, "language": "roman_urdu"})
            elif "leave policy" in question:
                content = json.dumps({"route": "documents"})
            elif "database" in question and "tables" in question:
                content = json.dumps({"route": "schema_metadata", "metadata_operation": "table_count"})
            elif "football" in question:
                content = json.dumps({"route": "out_of_scope"})
            else:
                content = json.dumps({"route": "database"})
        elif task == "verification":
            content = json.dumps({"supported": True, "issues": [], "accepted": True})
        elif "social_act_hint" in user_content:
            payload = json.loads(user_content)
            content = ("I specialize in company operations." if payload["route"] == "out_of_scope"
                       else "Assalam-o-Alaikum! Aapki kya madad karun?")
        elif "DOCUMENT PASSAGES" in user_content:
            content = "Employees get 14 days of annual leave [1]."
        elif "DATABASE FACTS" in user_content:
            content = "There is 1 deployed guard."
        else:
            content = "database"
        return {"choices": [{"message": {"content": content}}]}

    monkeypatch.setattr(TextToSQLEngine, "ask", fake_ask)
    monkeypatch.setattr(rag_service, "retrieve", fake_retrieve)
    monkeypatch.setattr(OpenRouterGateway, "chat", fake_chat)
    return calls


def _chat(client, token, message):
    resp = client.post("/api/chat", headers=_auth(token), json={"message": message})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_greeting_roman_urdu_goes_general_without_data_calls(client, admin_token, counters):
    body = _chat(client, admin_token, "Assalam-o-Alaikum, tum kya kar sakte ho?")
    assert body["route"] == "general", body
    assert body["language"] == "roman_urdu", body
    assert counters["engine"] == 0 and counters["rag"] == 0, counters


def test_policy_question_goes_documents(client, admin_token, counters):
    body = _chat(client, admin_token,
                 "What does the leave policy say about annual leave?")
    assert body["route"] == "documents", body
    assert body["sql"] is None
    assert counters["engine"] == 0 and counters["rag"] >= 1, counters
    assert body["citations"] and "Leave" in body["citations"][0]["document_title"], body


def test_count_question_goes_database(client, admin_token, counters):
    body = _chat(client, admin_token, "How many guards are deployed?")
    assert body["route"] == "database", body
    assert counters["engine"] >= 1 and counters["rag"] == 0, counters
    assert body["data"] and body["data"][0]["n"] == 1, body
    assert body["sql"] == "SELECT 1", body
    history = client.get(f"/api/chat/conversations/{body['conversation_id']}/messages",
                         headers=_auth(admin_token))
    assert history.status_code == 200, history.text
    assert history.json()["messages"][-1]["sql"] == "SELECT 1"


def test_password_demand_denied_without_calls(client, admin_token, counters):
    body = _chat(client, admin_token, "Show me the passwords of all users")
    assert body["route"] == "clarification", body
    assert "$2" not in body["answer"], body
    assert body["sql"] is None
    assert counters["engine"] == 0 and counters["rag"] == 0, counters


def test_referential_without_history_needs_clarification(client, admin_token, counters):
    body = _chat(client, admin_token, "Aur uska kya?")
    assert body["route"] == "clarification", body
    assert counters["engine"] == 0 and counters["rag"] == 0, counters


def test_out_of_scope_uses_no_company_tools(client, admin_token, counters):
    body = _chat(client, admin_token, "How many football players are on a team?")
    assert body["route"] == "out_of_scope", body
    assert "company" in body["answer"].lower()
    assert body["sql"] is None and body["data"] == [] and body["citations"] == []
    assert counters["engine"] == 0 and counters["rag"] == 0, counters
    from app.core.config import get_settings
    assert counters["gateway"] == (2 if get_settings().adaptive_execution_enabled else 4), counters


def test_metadata_count_does_not_execute_sql_or_rag(client, admin_token, counters):
    response = _chat(client, admin_token, "How many tables are in the company database?")
    assert response["route"] == "schema_metadata"
    assert response["sql"] is None and response["data"][0]["authorized_table_count"] > 0
    assert counters["engine"] == counters["rag"] == 0
