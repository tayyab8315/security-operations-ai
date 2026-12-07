"""Catalog-derived structural smoke cases, kept outside generation prompts.

These cases test physical table reachability, not reviewed business meaning.
References are deterministic read-only SQL; use the normal benchmark grader.
"""
from __future__ import annotations
import re

from app.database.models import Role
from app.text_to_sql.validator import validate_sql

IDENTIFIER = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def structural_cases(catalog, *, role=Role.admin, validate=None):
    if role != Role.admin:
        raise ValueError("Structural benchmark is administrator-only")
    validate = validate or (lambda sql: validate_sql(sql, role, catalog).ok)
    cases, excluded = [], []
    for table in catalog.table_names():
        if not IDENTIFIER.fullmatch(table) or not catalog.role_can_access_table(role,table):
            excluded.append({"table":table,"reason":"not_authorized_or_unsupported_identifier"})
            continue
        visible = [c for c in catalog.visible_columns(role,table) if IDENTIFIER.fullmatch(c.name)]
        if not visible:
            excluded.append({"table":table,"reason":"no_visible_columns"})
            continue
        candidates = [("rows", f"Count all physical records in the database table {table}, without any status or date filters.",
                       f"SELECT COUNT(*) AS record_count FROM `{table}`")]
        # A different projection that is applicable even to keyless tables.
        # Prefer a nullable column, making COUNT(column) observably different
        # from COUNT(*) on a fixture with NULLs. No values or credentials read.
        column = sorted(visible,key=lambda c:(not c.nullable,c.name))[0].name
        candidates.append(("nonnull",f"How many records in the database table {table} have a non-NULL value in the column {column}?",
                           f"SELECT COUNT(`{column}`) AS value_count FROM `{table}`"))
        for kind,question,sql in candidates:
            if validate(sql):
                cases.append({"id":f"struct_{table}_{kind}","category":"structural_smoke",
                              "question":question,"reference_sql":sql})
            else:
                excluded.append({"table":table,"reason":f"{kind}_reference_rejected"})
    return cases, excluded


def main():
    import json
    from app.schema_catalog.service import load_catalog
    from app.evaluation.coverage import coverage_report
    cat = load_catalog()
    cases, excluded = structural_cases(cat)
    print(json.dumps({"coverage":coverage_report(cases,cat),"excluded":excluded,
                      "suite_type":"structural_smoke","accuracy_assessed":False},indent=2))


if __name__ == "__main__":
    main()
