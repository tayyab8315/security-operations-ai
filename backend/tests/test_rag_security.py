"""Offline security and grounding regression tests, no real providers."""
import json
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database.models import Document, DocumentChunk, UserApp
from app.rag.access import authorized_candidates
from app.rag import service
from app.ingestion.service import _validate, UploadValidationError
from app.workflows.graph import ChatWorkflow
from app.workflows.agent_tools import check_draft


@pytest.mark.parametrize("name",["../private.txt","/tmp/private.txt","C:\\private.txt","folder\\private.txt","bad\x00.txt","bad.txt "])
def test_unsafe_upload_names(name):
    with pytest.raises(UploadValidationError):
        _validate(name,b"hello")


def test_current_document_scope_rechecked_and_stale_points_rejected():
    engine=create_engine("sqlite://")
    for model in (UserApp,Document,DocumentChunk):
        model.__table__.create(engine)
    with Session(engine) as db:
        doc=Document(id=1,owner_id=7,title="Current title",filename="x.txt",mime="text/plain",
            size=1,sha256="a"*64,allowed_roles=["guard"],status="indexed")
        ch=DocumentChunk(id=2,document_id=1,chunk_index=0,section="Current section",
            page=3,char_count=1,point_id="point")
        db.add_all([doc,ch]);db.commit()
        row={"doc_id":1,"chunk_id":2,"point_id":"point","title":"Stale title","text":"Evidence"}
        hits=authorized_candidates([row,{**row,"point_id":"old"},{**row,"doc_id":99},{**row,"chunk_id":999}],
            user_id=8,role="guard",session=db)
        assert len(hits)==1 and hits[0]["title"]=="Current title" and hits[0]["page"]==3
        doc.allowed_roles=[];db.commit()
        assert not authorized_candidates([row],user_id=8,role="guard",session=db)
        assert authorized_candidates([row],user_id=7,role="guard",session=db)
        doc.status="failed";db.commit()
        assert not authorized_candidates([row],user_id=7,role="guard",session=db)
    engine.dispose()


@pytest.mark.parametrize("supported",[True,False])
def test_direct_rag_answer_requires_independent_review(monkeypatch,supported):
    rows=[{"title":"Policy","section":"Leave","page":1,"doc_id":7,"text":"Annual leave is 14 days.","dense_score":.9}]
    monkeypatch.setattr(service,"retrieve",lambda **kwargs:rows)
    calls=[]
    class Gateway:
        def chat(self,*,task,messages,**kwargs):
            calls.append(task)
            content="Annual leave is 14 days [1]." if task=="rag" else json.dumps({"supported":supported,"issues":[] if supported else ["Unsupported"]})
            return {"choices":[{"message":{"content":content}}]}
    monkeypatch.setattr(service,"OpenRouterGateway",Gateway)
    result=service.answer_question(query="Annual leave?",user_id=1,role="admin")
    assert calls==["rag","verification"]
    assert result["status"]==("answered" if supported else "insufficient_evidence")
    assert bool(result["citations"])==supported


def test_hybrid_runs_canonical_questions_once_and_preserves_denial():
    w=ChatWorkflow.__new__(ChatWorkflow)
    calls=[]
    def db(state,q):
        calls.append(("db",q))
        return {"status":"denied"}
    def doc(state,q):
        calls.append(("doc",q))
        return {"status":"evidence","chunks":[]}
    w._run_database=db;w._run_documents=doc
    result=w.node_hybrid({"resolved_question":"Compare both","sub_db_question":"Count site 4 in October",
                          "sub_doc_question":"October policy"})
    assert calls==[("db","Count site 4 in October"),("doc","October policy")]
    assert result["db_result"]["status"]=="denied"
    assert result["doc_result"]["status"]=="evidence"


def test_rejected_document_draft_never_returns_raw_passage():
    w=ChatWorkflow.__new__(ChatWorkflow);w._llm_calls=0
    w._llm_text=lambda **kwargs:"A claim [1]."
    w.gateway=SimpleNamespace(chat=lambda **kwargs:{"choices":[{"message":{"content":'{"supported":false,"issues":["Not relevant"]}'}}]})
    state={"detected_language":"english","route":"documents","resolved_question":"What is the rule?",
        "doc_result":{"status":"evidence","chunks":[{"title":"Policy","doc_id":1,"text":"Unrelated raw passage","page":1}]},
        "verification":{"allowed_numbers":[]}}
    result=w.node_respond(state)
    assert "Unrelated raw passage" not in result["final_answer"]
    assert not result["citations"] and not result["verification"]["draft_accepted"]
    assert check_draft("Policy [1]",set(),0,lambda s:set())
