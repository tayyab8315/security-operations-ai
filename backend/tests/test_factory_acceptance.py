"""Opt-in integration tests against disposable synthetic MariaDB pilot.

The model is scripted ONLY in tests. These tests prove pipeline wiring,
not natural-language generalization or measured live-model accuracy.
"""
import json
import os
from pathlib import Path
import pytest

pytestmark=pytest.mark.skipif(os.environ.get("ACCEPTANCE_FIXTURE")!="disposable" or
    os.environ.get("COMPANY_PILOT_ENABLED")!="true",reason="Dedicated factory pilot only")


def test_real_reference_results_and_access():
    from app.company.registry import get_company_profile
    from app.evaluation.benchmark import cases,reference
    from app.database.models import Role
    from app.text_to_sql.validator import validate_sql
    from app.core.config import PROJECT_ROOT
    from app.company.pilot_live import verify_pilot_live
    assert get_company_profile().id=="acceptance_factory"
    verify_pilot_live()
    expected=json.loads((PROJECT_ROOT/"storage/private/acceptance/expected.json").read_text())
    for case in cases().values():
        result=reference(case)
        assert sorted([list(row.values()) for row in result.rows])==sorted(expected[case["id"]]),case["id"]
    assert not validate_sql("SELECT api_key FROM machines",Role.admin).ok
    assert not validate_sql("SELECT state FROM machines",Role.client).ok
    assert not validate_sql("SELECT * FROM machines",Role.admin).ok
    assert not validate_sql("DELETE FROM machines",Role.admin).ok
    assert not validate_sql("SELECT name FROM other.machines",Role.admin).ok
    assert validate_sql("SELECT name FROM machines",Role.client).ok


def test_real_symbolic_engine_with_scripted_model():
    from app.text_to_sql.engine import TextToSQLEngine
    from app.database.models import Role
    class Scripted:
        def chat(self,*,task,messages,**kwargs):
            prompt=messages[0]["content"]
            if task=="planning" and "Independently extract" in prompt:
                value={"outputs":["running machine count"],"simple_metric":"running_machine_count",
                       "entity_counts":[{"entity_id":"running_machine","target":"output","output_index":0,"distinct":True}],
                       "entity_population":"running_machine","percentage_outputs":[],"instructions":[]}
            elif task=="planning" and "Select the smallest" in prompt:
                value={"tables":["machines"],"simple_metric":"running_machine_count","explicit_projection_count":1}
            elif task=="verification":
                value={"accepted":True,"reason":"Fixture oracle"}
            else:
                raise AssertionError("Unexpected model task "+task)
            return {"choices":[{"message":{"content":json.dumps(value)}}]}
    from app.core.config import get_settings
    settings=get_settings().model_copy(update={"sql_joint_planning_enabled":False})
    out=TextToSQLEngine(gateway=Scripted(),settings=settings).ask("How many running machines are there?",role=Role.admin)
    assert out.status=="ok",out.error
    assert out.rows==[{"running_machine_count":2}]
    assert out.verification["generation_strategy"]=="symbolic"
    assert out.verification["verified"] is True


def test_authenticated_pilot_and_conversation_ownership(client,admin_credentials,db_session):
    from app.database.models import Role,UserApp,Conversation
    from app.auth.security import hash_password,create_access_token
    from uuid import uuid4
    token=client.post("/api/auth/login",json={"email":admin_credentials["email"],"password":admin_credentials["password"]})
    assert token.status_code==200
    headers={"Authorization":"Bearer "+token.json()["access_token"]}
    assert client.get("/api/company/context",headers=headers).json()["id"]=="acceptance_factory"
    assert len(client.get("/api/benchmark/cases",headers=headers).json()["cases"])==10
    assert client.get("/api/company/candidates",headers=headers).status_code==403
    assert client.get("/api/benchmark/cases").status_code in (401,403)
    other=UserApp(email=uuid4().hex+"@fixture.local",password_hash=hash_password("fixture-only-password"),role=Role.admin,is_active=True)
    regular=UserApp(email=uuid4().hex+"@fixture.local",password_hash=hash_password("fixture-only-password"),role=Role.client,is_active=True)
    db_session.add_all([other,regular]);db_session.flush()
    conv=Conversation(user_id=other.id,title="private fixture")
    db_session.add(conv);db_session.commit()
    assert client.get(f"/api/chat/conversations/{conv.id}/messages",headers=headers).status_code==404
    assert client.post("/api/auth/login",json={"email":regular.email,"password":"fixture-only-password"}).status_code in (401,403)
    forged={"Authorization":"Bearer "+create_access_token(subject=regular.email,role="client")}
    assert client.get("/api/benchmark/cases",headers=forged).status_code==403


def test_readiness_real_disposable_databases():
    from app.evaluation.readiness import report
    evidence=report(live=True)
    assert evidence["live_checks_passed"],evidence["live_checks"]
    assert evidence["live_checks"]=={"business_readonly_schema":"passed","app_principal_migration":"passed"}
    assert evidence["approved_metadata_tables"]==0
    assert evidence["approved_metadata_columns"]==0
    assert not evidence["metadata_review_complete"]
    assert not evidence["configuration_passed"]  # No real provider key in CI.
    assert not evidence["production_approved"]


def test_real_qdrant_document_permissions_and_stale_acl(monkeypatch,db_session,admin_credentials):
    """Real PostgreSQL + Qdrant, deterministic test vectors, no model network."""
    from app.database.models import UserApp, Role
    from app.ingestion.service import ingest_document,delete_document
    from app.rag import store
    from app.rag.access import authorized_candidates
    from uuid import uuid4
    class Embedder:
        dim=3
        def embed(self,texts):
            return [[1.0,0.0,0.0] for _ in texts]
    monkeypatch.setattr(store,"get_embedder",lambda:Embedder())
    owner=db_session.query(UserApp).filter_by(email=admin_credentials["email"]).one()
    reader=UserApp(email=uuid4().hex+"@fixture.local",password_hash="fixture-only",
                   role=Role.guard,is_active=True)
    db_session.add(reader);db_session.commit()
    doc=ingest_document(db_session,owner_id=owner.id,owner_email=owner.email,
        filename="acceptance-policy.txt",data=b"Fixture policy: wear the approved safety badge.",
        allowed_roles=["guard"])
    client=store.get_client()
    try:
        def search(user_id,role):
            return store.hybrid_search(client,query="approved safety badge",user_id=user_id,role=role,top_k=5)
        hits=search(reader.id,"guard")
        assert any(h["doc_id"]==doc.id for h in hits)
        doc.allowed_roles=[];db_session.commit()  # Qdrant still has the old role.
        assert not any(h["doc_id"]==doc.id for h in search(reader.id,"guard"))
        assert any(h["doc_id"]==doc.id for h in search(owner.id,"admin"))
        doc_id=doc.id
        delete_document(db_session,doc=doc,actor_email=owner.email)
        assert not authorized_candidates(hits,user_id=owner.id,role="admin")
        assert not any(h["doc_id"]==doc_id for h in search(owner.id,"admin"))
    finally:
        client.close()
