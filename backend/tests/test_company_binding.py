import json
from types import SimpleNamespace
import pytest
from app.company.binding import validate_deployment_binding


def test_startup_binding_rejects_database_and_catalog_mismatch(tmp_path):
    path=tmp_path/"catalog.json"
    path.write_text(json.dumps({"database":"company_db"}))
    profile=SimpleNamespace(catalog_path=str(path))
    settings=SimpleNamespace(catalog_file=path,business_db_name="company_db")
    validate_deployment_binding(settings,profile)
    settings.business_db_name="other_db"
    with pytest.raises(ValueError):
        validate_deployment_binding(settings,profile)
    settings.business_db_name="company_db"
    settings.catalog_file=tmp_path/"different.json"
    with pytest.raises(ValueError):
        validate_deployment_binding(settings,profile)
