from app.schema_catalog.service import load_catalog
from app.evaluation.structural_suite import structural_cases
from app.evaluation.coverage import coverage_report
from app.text_to_sql.validator import validate_sql
from app.database.models import Role


def test_current_catalog_structural_suite_covers_every_authorized_table():
    cat=load_catalog()
    cases, excluded=structural_cases(cat)
    report=coverage_report(cases,cat)
    expected={t for t in cat.table_names() if cat.role_can_access_table(Role.admin,t)
              and cat.visible_columns(Role.admin,t)}
    assert set(report["cases_by_table"]) == expected
    assert all(validate_sql(c["reference_sql"],Role.admin,cat).ok for c in cases)
    assert len({c["id"] for c in cases})==len(cases)
    assert all(c["category"]=="structural_smoke" for c in cases)
    assert report["accuracy_assessed"] is False
    assert len(expected)==len(cat.table_names())
    assert not excluded
