from pathlib import Path
from app.core.config import PROJECT_ROOT
from app.database.models import Role
from app.evaluation.manifest import read_manifest
from app.evaluation.coverage import coverage_report
from app.schema_catalog.service import load_catalog
from app.text_to_sql.validator import validate_sql


def test_draft_reference_sql_is_read_only_and_catalog_valid():
    catalog=load_catalog()
    cases=read_manifest(PROJECT_ROOT/"backend/app/evaluation/business_expansion.draft.json")
    assert len(cases)==8
    for case in cases:
        checked=validate_sql(case["reference_sql"],Role.admin,catalog)
        assert checked.ok,(case["id"],checked.errors)
    report=coverage_report(cases,catalog)
    assert not report["invalid_case_ids"]
    assert report["covered_table_count"]>=10
