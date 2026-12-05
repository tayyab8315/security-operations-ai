"""Independent result comparison for the admin benchmark.

Trusted static reference SQL is never added to generation prompts. Compare
ordered columns and unordered rows with multiplicity, not SQL strings.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from app.company.registry import get_company_profile, resolve_path

from app.database.models import Role
from app.execution.service import execute_sql
from app.text_to_sql.validator import validate_sql


@lru_cache(maxsize=1)
def cases():
    path = get_company_profile().benchmark_path
    if path is None:
        raise RuntimeError("No reviewed benchmark configured for this company")
    entries = json.loads(resolve_path(path).read_text(encoding="utf-8"))
    if len(entries) != 100 or len({case["id"] for case in entries}) != 100:
        raise RuntimeError("Invalid benchmark manifest")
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
    if any(len(row) != len(expected.columns) for row in got):
        return "failed", "Output column count differs."
    if signature(expected.rows, expected.columns) != signature(got):
        return "failed", "Result rows differ (values, column order or multiplicity)."
    if not got:
        # An empty result has no visible output columns in the chat response.
        # Do not inflate the accuracy score with vacuous empty-set matches.
        return "inconclusive", "Both results are empty; result equality alone cannot establish correctness."
    return "passed", "Reference result matches."
