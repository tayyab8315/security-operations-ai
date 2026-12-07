"""Independent result comparison for the admin benchmark.

Trusted static reference SQL is never added to generation prompts. Compare
ordered columns and unordered rows with multiplicity, not SQL strings.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from app.evaluation.manifest import read_manifest
from app.company.registry import get_company_profile, resolve_path

from app.database.models import Role
from app.execution.service import execute_sql
from app.text_to_sql.validator import validate_sql


@lru_cache(maxsize=1)
def cases():
    path = get_company_profile().benchmark_path
    if path is None:
        raise RuntimeError("No reviewed benchmark configured for this company")
    profile = get_company_profile()
    entries = read_manifest(resolve_path(path), expected_count=100 if profile.runtime == "security_v1" else None)
    from app.core.config import get_settings
    if get_settings().benchmark_structural_suite_enabled:
        from app.evaluation.structural_suite import structural_cases
        from app.schema_catalog.service import load_catalog
        smoke, _ = structural_cases(load_catalog())
        if {c["id"] for c in entries} & {c["id"] for c in smoke}:
            raise ValueError("Structural benchmark IDs overlap reviewed cases")
        entries = [*entries, *smoke]
    if get_settings().benchmark_relationship_suite_enabled:
        from app.evaluation.relationship_suite import relationship_cases
        from app.schema_catalog.service import load_catalog
        relations,_=relationship_cases(load_catalog())
        if {c["id"] for c in entries} & {c["id"] for c in relations}:
            raise ValueError("Relationship benchmark IDs overlap other cases")
        entries=[*entries,*relations]
    return {case["id"]: case for case in entries}


def canonical(value):
    # Keep text distinct from numbers; do not equate NULL, zero or empty text.
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float, Decimal)):
        try:
            return ("number", Decimal(str(value)).quantize(Decimal("0.000001")))
        except InvalidOperation:
            return ("number", str(value))
    return ("text", str(value))


def signature(rows, columns=None):
    result = Counter()
    for row in rows:
        keys = columns if columns is not None else list(row)
        if set(keys) != set(row):
            raise ValueError("Inconsistent result columns")
        result[tuple(canonical(row[k]) for k in keys)] += 1
    return result


def reference(case):
    sql = case["reference_sql"]
    validation = validate_sql(sql, Role.admin)
    if not validation.ok:
        raise ValueError("Reference SQL failed validation")
    result = execute_sql(sql)
    if result.truncated:
        raise ValueError("Reference exceeded row cap")
    return result


def comparison_dimensions(expected, actual):
    """Separate result evidence from semantics and workflow success."""
    completed = (actual.get("route") == "database" and
                 (actual.get("verification") or {}).get("db_status") == "ok" and
                 (actual.get("query_details") or {}).get("verified") is True and bool(actual.get("sql")))
    if not completed:
        return {"execution": "not_completed", "projection": "not_assessed", "result": "not_assessed",
                "semantic": "not_independently_assessed"}
    rows = actual.get("data") or []
    columns = actual.get("result_columns")
    if columns is None and rows:
        columns = list(rows[0])
    projection = "not_assessed" if columns is None else ("match" if len(columns)==len(expected.columns) else "mismatch")
    try:
        match = signature(expected.rows, expected.columns)==signature(rows, columns)
    except ValueError:
        match = False
    return {"execution":"completed","projection":projection,"result":"match" if match else "mismatch",
            "semantic":"not_independently_assessed","empty_match":bool(match and not rows)}


def grade(expected, actual, after=None):
    if after is not None and (expected.columns != after.columns or
                              signature(expected.rows, expected.columns) != signature(after.rows, after.columns)):
        return "data_changed", "Reference results changed during the run."
    if actual.get("route") != "database":
        return "failed", "Expected database route; got " + str(actual.get("route"))
    if (actual.get("verification") or {}).get("db_status") != "ok":
        return "failed", "Database workflow did not complete successfully."
    details = actual.get("query_details") or {}
    if details.get("verified") is not True or not actual.get("sql"):
        return "failed", "No verified executed SQL."
    got = actual.get("data") or []
    columns = actual.get("result_columns")
    if (columns is not None and len(columns) != len(expected.columns)) or any(len(row) != len(expected.columns) for row in got):
        return "failed", "Output column count differs."
    if signature(expected.rows, expected.columns) != signature(got, columns):
        return "failed", "Result rows differ (values, column order or multiplicity)."
    if not got:
        # An empty result has no visible output columns in the chat response.
        # Do not inflate the accuracy score with vacuous empty-set matches.
        return "inconclusive", "Both results are empty; result equality alone cannot establish correctness."
    return "passed", "Reference result matches."
