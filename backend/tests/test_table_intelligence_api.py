"""Exercise real API role dependencies and atomic revision/audit writes offline."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import table_intelligence as routes
from app.auth.deps import CurrentUser, get_current_user
from app.core.errors import AppError
from app.database.models import Role, SemanticTableRevision, AuditLog
from app.database.session import get_db
from app.semantic_layer.table_registry import digest


@pytest.fixture
def setup(monkeypatch):
    from types import SimpleNamespace
    from fastapi.responses import JSONResponse
    expected = {"company_id":"example", "profile_version":1, "schema_digest":"a"*64, "scope_digest":"b"*64}
    visible = {"widgets":{"columns":{"id":{"type":"INT","nullable":False}}}}
    meaning = {"business_meaning":"Widgets","row_grain":"One widget","column_meanings":{"id":"Identifier"},
               "synonyms":[],"review_questions":["Confirm identity?"]}
    draft = {**expected,"state":"unconfirmed","tables":{"widgets":{"state":"pending_review","proposal":meaning}}}
    settings = SimpleNamespace(semantic_table_review_ui_enabled=True, semantic_table_registry_enabled=False)
    monkeypatch.setattr(routes,"get_settings",lambda:settings)
    monkeypatch.setattr(routes,"load_catalog",lambda:None)
    monkeypatch.setattr(routes,"current_binding",lambda _: (expected,visible))
    monkeypatch.setattr(routes,"load_proposal",lambda _:draft)
    engine = create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    SemanticTableRevision.__table__.create(engine)
    AuditLog.__table__.create(engine)
    app = FastAPI()
    @app.exception_handler(AppError)
    async def errors(request, exc):
        return JSONResponse(status_code=exc.status_code,content={"error":str(exc)})
    app.include_router(routes.router)
    user = CurrentUser(id=1,email="admin@example.com",role=Role.admin)
    app.dependency_overrides[get_current_user] = lambda: user
    def db():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_db] = db
    with TestClient(app) as client:
        yield client,engine,user,settings,{**expected,"proposal_digest":digest(draft),
            "expected_revision":0,"confirmed":True,"tables":{"widgets":meaning}}
    engine.dispose()


def test_review_publish_conflict_and_rollback_are_audited(setup):
    client, engine, user, settings, body = setup
    url = "/api/admin/database-intelligence"
    assert client.get(url).json()["latest_revision"] == 0
    assert client.post(url+"/publish",json={**body,"confirmed":False}).status_code == 409
    assert client.post(url+"/publish",json=body).json()["revision"] == 1
    assert client.post(url+"/publish",json=body).status_code == 409
    assert client.post(url+"/rollback",json={"revision":1,"expected_revision":1,"confirmed":True}).json()["revision"] == 2
    with Session(engine) as session:
        assert len(session.scalars(select(SemanticTableRevision)).all()) == 2
        assert [r.action for r in session.scalars(select(AuditLog).order_by(AuditLog.id)).all()] == [
            "semantic_tables.publish","semantic_tables.rollback"]


def test_review_is_admin_only_and_opt_in(setup):
    client, engine, user, settings, body = setup
    url = "/api/admin/database-intelligence"
    settings.semantic_table_review_ui_enabled = False
    assert client.get(url).status_code == 403
    assert client.post(url+"/publish",json=body).status_code == 403
    settings.semantic_table_review_ui_enabled = True
    user.role = Role.guard
    assert client.get(url).status_code == 403
    assert client.post(url+"/publish",json=body).status_code == 403
