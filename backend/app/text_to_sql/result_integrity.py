"""Verify result envelopes and directly observable SQL output invariants.

No check here proves that the original business intent was interpreted
correctly. No raw values enter diagnostic messages.
"""
from __future__ import annotations

import math
from sqlglot import exp


def result_integrity_errors(result, tree):
    """Return safe error codes for malformed or inconsistent DB results."""
    columns = result.columns
    rows = result.rows
    if (not isinstance(columns, list) or not columns
            or any(not isinstance(c, str) or not c.strip() for c in columns)):
        return ["result_columns_invalid"]
    if len(set(c.casefold() for c in columns)) != len(columns):
        return ["result_columns_duplicate"]
    if not isinstance(rows, list):
        return ["result_rows_invalid"]
    errors = []
    if type(result.row_count) is not int or result.row_count != len(rows):
        errors.append("result_row_count_mismatch")
    if type(result.truncated) is not bool:
        errors.append("result_truncation_flag_invalid")
    expected_keys = set(columns)
    for row in rows:
        if not isinstance(row, dict) or set(row) != expected_keys:
            errors.append("result_row_shape_mismatch")
            continue
        if any(value is not None and (type(value) not in (str, int, float, bool)
               or type(value) is float and not math.isfinite(value)) for value in row.values()):
            errors.append("result_value_invalid")
    if isinstance(tree, exp.Select):
        projections = tree.selects
        # Stars can expand to many fields. Explicit aliases and direct COUNT
        # outputs are checked only when positions can be aligned safely.
        if not any(isinstance(p, exp.Star) or
                   isinstance(p, exp.Column) and isinstance(p.this, exp.Star)
                   for p in projections):
            if len(projections) != len(columns):
                errors.append("result_projection_count_mismatch")
            else:
                for i, p in enumerate(projections):
                    if isinstance(p, exp.Alias) and p.alias.casefold() != columns[i].casefold():
                        errors.append("result_sql_alias_mismatch")
                    node = p.this if isinstance(p, exp.Alias) else p
                    if isinstance(node, exp.Count):
                        # SQL COUNT itself cannot return NULL, a fractional
                        # number or a negative count. Do not apply this to
                        # derived arithmetic, ratios or other aggregates.
                        for row in rows:
                            if isinstance(row, dict) and columns[i] in row:
                                value = row[columns[i]]
                                if type(value) is not int or value < 0:
                                    errors.append("result_count_domain_invalid")
    return list(dict.fromkeys(errors))
