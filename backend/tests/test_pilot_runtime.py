"""Offline checks for pilot safety boundaries. No real services or LLM."""
import json
from types import SimpleNamespace
import pytest
from app.company.pilot_live import readonly_grants, check_document_dir
from app.evaluation.manifest import read_manifest


def test_only_direct_scoped_read_grants():
    assert readonly_grants(["GRANT USAGE ON *.* TO 'u'@'host'","GRANT SELECT ON \x60demo\x60.* TO 'u'@'host'"],"demo")
    assert readonly_grants(["GRANT SELECT ON demo.orders TO 'u'@'host'"],"demo")
    for grant in ["GRANT SELECT ON *.* TO 'u'@'host'","GRANT SELECT, INSERT ON demo.* TO 'u'@'host'",
                  "GRANT SELECT ON other.* TO 'u'@'host'","GRANT some_role TO 'u'@'host'",
                  "GRANT SELECT ON demo.* TO 'u'@'host' WITH GRANT OPTION"]:
        assert not readonly_grants([grant],"demo")


def test_document_binding_is_fail_closed(tmp_path):
    path=tmp_path/"company"
    assert not check_document_dir(path,"hash",True)
    with pytest.raises(ValueError):
        check_document_dir(path,"hash",False)
    path.mkdir()
    (path/"old-document").write_text("data")
    with pytest.raises(ValueError):
        check_document_dir(path,"hash",True)
    (path/"old-document").unlink()
    (path/".company-binding").write_text("hash")
    assert check_document_dir(path,"hash",False)
    with pytest.raises(ValueError):
        check_document_dir(path,"other",False)


def test_variable_manifest_size_and_duplicate_questions(tmp_path):
    path=tmp_path/"cases.json"
    item={"id":"m1","category":"manufacturing","question":"Count machines","reference_sql":"SELECT COUNT(*) FROM machines"}
    path.write_text(json.dumps([item]))
    assert read_manifest(path)==[item]
    with pytest.raises(ValueError):
        read_manifest(path,expected_count=100)
    path.write_text(json.dumps([item,{**item,"id":"m2"}]))
    with pytest.raises(ValueError):
        read_manifest(path)


def test_pilot_config_binds_reviewed_artifacts(tmp_path):
    from app.company.pilot_binding import check_pilot_configuration,sha
    catalog=tmp_path/"schema.json"
    suite=tmp_path/"suite.json"
    catalog.write_text("{}")
    suite.write_text("[]")
    b=dict(deployment_id="a"*32,catalog_sha256=sha(catalog),benchmark_sha256=sha(suite),
           business_db_name="demo_business",business_db_user="demo_ro",app_db_name="demo_app",
           app_db_user="demo_user",redis_url="redis://localhost:6380/0",qdrant_url="http://localhost:6334",
           qdrant_collection="demo_documents",document_storage_dir=str(tmp_path/"demo"))
    p=SimpleNamespace(id="demo",pilot_binding=b,catalog_path=str(catalog),benchmark_path=str(suite))
    s=SimpleNamespace(**{k:b[k] for k in ("business_db_name","business_db_user","app_db_name","app_db_user","redis_url","qdrant_url")},
        qdrant_documents_collection=b["qdrant_collection"],document_storage_root=tmp_path/"demo",
        catalog_file=catalog,business_db_password="test",app_db_password="test",jwt_secret="x"*32,
        jwt_algorithm="HS256",sql_semantic_review_enabled=True,sql_semantic_requirements_enabled=True,
        company_onboarding_ui_enabled=False)
    check_pilot_configuration(s,p)
    s.app_db_name="security_assistant_app"
    with pytest.raises(ValueError):
        check_pilot_configuration(s,p)
    s.app_db_name=b["app_db_name"]
    suite.write_text("[{}]")
    with pytest.raises(ValueError):
        check_pilot_configuration(s,p)


def test_generated_questions_have_no_reference_answers(tmp_path):
    from app.company.entity_rules import EntityRule
    from app.onboarding.benchmark_draft import draft_questions
    data={"tables":[{"name":"machines","primary_key":["id"],"columns":[{"name":"id","type":"INT"},{"name":"state","type":"VARCHAR"},{"name":"api_key","type":"VARCHAR"}]}]}
    p=SimpleNamespace(column_grants={"admin":{"machines":["id","state"]}},entity_rules={"machine":EntityRule(description="Machine",table="machines",key="id")})
    def call(messages):
        assert "api_key" not in messages[-1]["content"]
        return {"choices":[{"message":{"content":json.dumps({"questions":[{"category":"machines","question":f"List machine number {i}"} for i in range(10)]})}}]}
    entries=draft_questions(p,data,10,call=call)
    assert len(entries)==10 and all(not c["reference_sql"] for c in entries)
    path=tmp_path/"draft.json"
    path.write_text(json.dumps(entries))
    with pytest.raises(ValueError):
        read_manifest(path)
