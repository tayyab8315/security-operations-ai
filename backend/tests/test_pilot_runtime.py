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
