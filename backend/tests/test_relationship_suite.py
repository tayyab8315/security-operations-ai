from app.schema_catalog.service import catalog_from_data,load_catalog
from app.evaluation.relationship_suite import relationship_cases
from app.evaluation.coverage import coverage_report
from app.text_to_sql.validator import validate_sql
from app.database.models import Role


def test_every_eligible_declared_fk_gets_independent_read_only_cases():
    from app.schema_catalog.relationships import relationship_groups
    cat=load_catalog()
    meta={n:{"columns":[c.name for c in cat.visible_columns(Role.admin,n)]}
          for n in cat.table_names() if cat.role_can_access_table(Role.admin,n)}
    groups=relationship_groups(cat,meta)
    cases,excluded=relationship_cases(cat)
    assert len(cases)+len(excluded)==2*len(set(groups))
    assert len(cases)>200
    assert len({c["id"] for c in cases})==len(cases)
    assert all(validate_sql(c["reference_sql"],Role.admin,cat).ok for c in cases)
    assert not coverage_report(cases,cat)["invalid_case_ids"]
    assert all(c["category"]=="structural_relationship" for c in cases)
