"""Read-only live MariaDB metadata audit; never auto-approve new columns.

A drift report is deliberately separate from refreshing the authorization
catalog. New columns/tables need sensitivity classification and role review.
The runtime gate caches successful checks for at most 60 seconds.
"""
from __future__ import annotations

from collections import defaultdict
from threading import Lock
from time import monotonic

from sqlalchemy import text

from app.database.business import get_business_engine
from app.schema_catalog.service import load_catalog

_COLUMNS = """
SELECT c.TABLE_NAME, c.COLUMN_NAME
FROM information_schema.COLUMNS c
JOIN information_schema.TABLES t
  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME
WHERE c.TABLE_SCHEMA = DATABASE() AND t.TABLE_TYPE = 'BASE TABLE'
"""
_KEYS = """
SELECT k.TABLE_NAME, k.CONSTRAINT_NAME, k.COLUMN_NAME,
       k.REFERENCED_TABLE_SCHEMA, k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME,
       k.ORDINAL_POSITION, DATABASE()
FROM information_schema.KEY_COLUMN_USAGE k
JOIN information_schema.TABLES t
  ON t.TABLE_SCHEMA = k.TABLE_SCHEMA AND t.TABLE_NAME = k.TABLE_NAME
WHERE k.TABLE_SCHEMA = DATABASE() AND t.TABLE_TYPE = 'BASE TABLE'
  AND (k.CONSTRAINT_NAME = 'PRIMARY' OR k.REFERENCED_TABLE_NAME IS NOT NULL)
ORDER BY k.TABLE_NAME, k.CONSTRAINT_NAME, k.ORDINAL_POSITION
"""


def compare_metadata(catalog, column_rows, key_rows):
    expected_columns = {(t.name, c.name) for t in catalog.tables.values() for c in t.columns}
    live_columns = {tuple(row) for row in column_rows}
    expected_pk = {t.name: tuple(t.primary_key) for t in catalog.tables.values() if t.primary_key}
    live_pk = defaultdict(list)
    live_fk = defaultdict(list)
    errors = []
    for table, name, col, ref_schema, ref_table, ref_col, position, database in key_rows:
        if name == "PRIMARY":
            live_pk[table].append((position, col))
        elif ref_schema == database:
            live_fk[(table, name)].append((col, ref_table, ref_col))
        else:
            errors.append("external-schema foreign key requires explicit review")
    expected_fk = {
        (t.name, tuple(sorted((fk["column"], fk["referenced_table"], fk["referenced_column"]) for fk in group)))
        for t in catalog.tables.values()
        for group in (t.foreign_key_groups or [[fk] for fk in t.foreign_keys])
    }
    actual_fk = {(table, tuple(sorted(group))) for (table, _), group in live_fk.items()}
    actual_pk = {table: tuple(c for _, c in sorted(cols)) for table, cols in live_pk.items()}
    for label, expected, actual in (
        ("columns", expected_columns, live_columns),
        ("foreign keys", expected_fk, actual_fk),
        ("primary keys", set(expected_pk.items()), set(actual_pk.items())),
    ):
        if expected != actual:
            errors.append(f"{label} differ: {len(expected - actual)} missing, {len(actual - expected)} unexpected")
    return errors


def inspect_live(catalog=None):
    catalog = catalog or load_catalog()
    with get_business_engine().connect() as conn:
        columns = conn.execute(text(_COLUMNS)).fetchall()
        keys = conn.execute(text(_KEYS)).fetchall()
    return compare_metadata(catalog, columns, keys)


_lock = Lock()
_last_success = None
_last_catalog = None
_last_detailed = False


def ensure_current(catalog, *, detailed=False):
    global _last_success, _last_catalog, _last_detailed
    with _lock:
        if _last_catalog is catalog and _last_detailed == detailed and _last_success is not None and monotonic() - _last_success < 60:
            return []
        errors = inspect_live(catalog)
        if not errors and detailed:
            from app.schema_catalog.change_tracking import detailed_live_errors
            errors = detailed_live_errors()
        if not errors:
            _last_success = monotonic()
            _last_catalog = catalog
            _last_detailed = detailed
        else:
            _last_success = None
        return errors


if __name__ == "__main__":
    problems = inspect_live()
    if problems:
        for problem in problems:
            print(problem)
        raise SystemExit(1)
    print("Live column, primary-key and foreign-key metadata match the reviewed catalog.")
