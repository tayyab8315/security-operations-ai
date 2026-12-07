from app.evaluation.coverage import coverage_report
from app.schema_catalog.service import catalog_from_data


def test_physical_coverage_ignores_cte_aliases_and_unknown_references():
    catalog = catalog_from_data({"tables":[{"name":n} for n in ("widgets","parts","events")]})
    cases = [
        {"id":"one","reference_sql":"WITH x AS (SELECT id FROM widgets) SELECT COUNT(*) FROM x"},
        {"id":"two","reference_sql":"SELECT w.id FROM widgets w JOIN parts p ON w.id=p.widget_id"},
        {"id":"bad","reference_sql":"SELECT id FROM unknown_table"},
    ]
    report = coverage_report(cases,catalog)
    assert report["cases_by_table"] == {"parts":1,"widgets":2}
    assert report["missing_tables"] == ["events"]
    assert report["invalid_case_ids"] == ["bad"]
    assert report["accuracy_assessed"] is False
