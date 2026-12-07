"""Offline structural benchmark coverage, not an accuracy score.

No SQL executes and no reference SQL enters runtime prompts. Count each
physical table only once per case, excluding derived aliases and CTE names.
"""
from __future__ import annotations
from collections import Counter
import json

from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope


def coverage_report(cases, catalog):
    known = set(catalog.table_names())
    counts = Counter()
    invalid = []
    for case in cases:
        try:
            tree = parse_one(case["reference_sql"], read="mysql")
            names = {source.name.lower() for scope in traverse_scope(tree)
                     for _, source in scope.selected_sources.values()
                     if isinstance(source, exp.Table)}
            if not names or not names.issubset(known):
                raise ValueError("Unknown physical table")
        except Exception:
            invalid.append(case["id"])
            continue
        counts.update(names)
    return {"case_count": len(cases), "catalog_table_count": len(known),
            "covered_table_count": len(counts), "missing_tables": sorted(known-set(counts)),
            "cases_by_table": dict(sorted(counts.items())), "invalid_case_ids": invalid,
            "accuracy_assessed": False}


def main():
    from app.evaluation.benchmark import cases
    from app.schema_catalog.service import load_catalog
    print(json.dumps(coverage_report(list(cases().values()), load_catalog()), indent=2))


if __name__ == "__main__":
    main()
