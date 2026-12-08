from types import SimpleNamespace
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.company import storage_scope
from app.database.models import UserApp, Document, DocumentChunk, Conversation
from app.rag.access import authorized_candidates


def test_storage_scope_and_vector_binding(monkeypatch):
    monkeypatch.setattr(storage_scope, "resolve_tenant", lambda: SimpleNamespace(deployment_id="a"*32))
    settings = SimpleNamespace(company_require_scoped_records=True)
    monkeypatch.setattr(storage_scope, "get_settings", lambda: settings)
    engine = create_engine("sqlite://")
    for model in (UserApp, Document, DocumentChunk, Conversation):
        model.__table__.create(engine)
    with Session(engine) as db:
        for i, tenant in enumerate(("a"*32, "b"*32, None), 1):
            db.add(Document(id=i, deployment_id=tenant, owner_id=7, title="Policy",
                filename="x.txt", mime="text/plain", size=1, sha256=str(i)*64,
                allowed_roles=["guard"], status="indexed"))
            db.add(DocumentChunk(id=i, document_id=i, chunk_index=0, char_count=1, point_id=str(i)))
            db.add(Conversation(id=i, deployment_id=tenant, user_id=7, title="Fixture"))
        db.commit()
        rows = [{"doc_id":i, "chunk_id":i, "point_id":str(i), "text":"evidence",
                 "deployment_id":tenant} for i,tenant in enumerate(("a"*32,"b"*32,None),1)]
        assert [r["doc_id"] for r in authorized_candidates(rows,user_id=7,role="guard",session=db)] == [1]
        assert not authorized_candidates([{**rows[0],"deployment_id":"b"*32}],user_id=7,role="guard",session=db)
        assert db.scalars(select(Conversation.id).where(storage_scope.record_scope(Conversation))).all() == [1]
        settings.company_require_scoped_records = False
        assert [r["doc_id"] for r in authorized_candidates(rows,user_id=7,role="guard",session=db)] == [1,3]
        assert db.scalars(select(Conversation.id).where(storage_scope.record_scope(Conversation)).order_by(Conversation.id)).all() == [1,3]
        assert not storage_scope.record_allowed("b"*32)
    engine.dispose()


def test_vector_filter_strict_and_legacy(monkeypatch):
    monkeypatch.setattr(storage_scope, "resolve_tenant", lambda: SimpleNamespace(deployment_id="a"*32))
    settings = SimpleNamespace(company_require_scoped_records=True)
    monkeypatch.setattr(storage_scope,"get_settings",lambda:settings)
    assert storage_scope.vector_scope().match.value == "a"*32
    settings.company_require_scoped_records=False
    assert len(storage_scope.vector_scope().should)==2
