from types import SimpleNamespace
from contextlib import nullcontext

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.auth.deps import CurrentUser
from app.company.tenant import TenantContext
from app.database.models import UserApp, Conversation, ChatMessage, Role
from app.core.errors import AppError
from app.api import chat, query


@pytest.mark.parametrize("role", [Role.admin, Role.guard])
@pytest.mark.parametrize("verified", [True, False])
def test_direct_query_disclosure(monkeypatch, role, verified):
    result = SimpleNamespace(status="ok", question="fixture", rows=[{"count":7}],
        columns=["count"], sql="SELECT 7", plan={"private":"plan"},
        verification={"verified":verified,"private":"diagnostic"}, summary="Count 7",
        model="fixture", usage={}, error=None, sql_hash="fixture", attempts=1)
    monkeypatch.setattr(query,"TextToSQLEngine",lambda:SimpleNamespace(ask=lambda *a,**k:result))
    monkeypatch.setattr(query,"business_tenant_scope",lambda _:nullcontext())
    monkeypatch.setattr(query,"write_audit",lambda *a,**k:None)
    response=query.query(query.QueryRequest(question="fixture"),CurrentUser(1,"fixture@example.test",role),None)
    assert response.answer_data == (result.rows if verified else [])
    assert response.status == ("ok" if verified else "error")
    assert response.sql == (result.sql if verified and role == Role.admin else None)
    assert response.plan == (result.plan if verified and role == Role.admin else None)
    if role != Role.admin:
        assert response.verification == {"verified":verified}
    if not verified:
        assert "7" not in response.summary


def test_history_scope_rejects_changed_role_identity_and_foreign_deployment(monkeypatch):
    from app.company import storage_scope
    tenant=TenantContext("company_a","a"*32,1)
    monkeypatch.setattr(storage_scope,"resolve_tenant",lambda:tenant)
    monkeypatch.setattr(storage_scope,"get_settings",lambda:SimpleNamespace(company_require_scoped_records=False))
    admin=CurrentUser(7,"fixture@example.test",Role.admin,11,tenant)
    engine=create_engine("sqlite://")
    for model in (UserApp,Conversation,ChatMessage):
        model.__table__.create(engine)
    with Session(engine) as db:
        db.add_all([
            Conversation(id=1,user_id=7,title="Current",deployment_id=tenant.deployment_id,principal_digest=chat.conversation_principal(admin)),
            Conversation(id=2,user_id=7,title="Foreign",deployment_id="b"*32,principal_digest=chat.conversation_principal(admin)),
            Conversation(id=3,user_id=7,title="Unbound",deployment_id=tenant.deployment_id),
        ])
        db.add(ChatMessage(conversation_id=1,role="assistant",text="Privileged fixture"))
        db.commit()
        assert chat.conversation_messages(1,admin,db)["messages"][0]["text"] == "Privileged fixture"
        assert [c["id"] for c in chat.list_conversations(admin,db)["conversations"]] == [1]
        for user,cid in [(admin,2),(admin,3),
            (CurrentUser(7,admin.email,Role.guard,11,tenant),1),
            (CurrentUser(7,admin.email,Role.admin,12,tenant),1),
            (CurrentUser(8,admin.email,Role.admin,11,tenant),1),
            (CurrentUser(7,admin.email,Role.admin,11,TenantContext("company_a","a"*32,2)),1)]:
            with pytest.raises(AppError) as exc:
                chat.conversation_messages(cid,user,db)
            assert exc.value.status_code == 404
    engine.dispose()
