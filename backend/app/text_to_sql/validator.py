"""SQL validation and safety (spec §5.8).

SQLGlot AST inspection with the MySQL dialect (MariaDB-compatible):

- exactly one statement; the statement must be a SELECT (CTEs allowed only
  when they wrap a SELECT);
- any write/DDL node anywhere in the tree (INSERT/UPDATE/DELETE/DROP/
  ALTER/CREATE/MERGE/TRUNCATE/GRANT/LOAD DATA/SELECT INTO) rejects;
- dangerous functions (LOAD_FILE, SLEEP, BENCHMARK, GET_LOCK, ...) reject;
- every referenced table must exist in the catalog and be accessible to
  the caller's role; every referenced column must exist and pass the
  Phase 2 permission checks — hard-denied columns (password/token/secret)
  are rejected for EVERY role, sensitive columns for non-admin roles;
- LIMIT, when present, must be <= MAX_LIMIT.

Fails closed: an unparseable statement is rejected, never executed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from app.auth.permissions import check_column_access, check_table_access, load_catalog_index
from app.database.models import Role
from app.schema_catalog.service import Catalog, load_catalog

MAX_LIMIT = 1000

FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create,
    exp.Merge, exp.TruncateTable, exp.Grant, exp.Cache, exp.LoadData,
    exp.Into,  # SELECT ... INTO (writes / OUTFILE / DUMPFILE)
)
DENIED_FUNCTIONS = {
    "LOAD_FILE", "SLEEP", "BENCHMARK", "GET_LOCK", "RELEASE_LOCK",
    "IS_FREE_LOCK", "MASTER_POS_WAIT", "WAIT_FOR_EXECUTED_GTID_SET",
}


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    columns: list[tuple[str, str]] = field(default_factory=list)  # (table, column)


def _cte_names(tree: exp.Expression) -> set[str]:
    return {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}


def _referenced_tables(tree: exp.Expression, ctes: set[str]) -> list[str]:
    names: list[str] = []
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name and name not in ctes and name not in names:
            names.append(name)
    return names


def validate_sql(sql: str, role: Role, catalog: Catalog | None = None) -> ValidationResult:
    catalog = catalog or load_catalog()
    errors: list[str] = []
    if not sql or not sql.strip():
        return ValidationResult(False, ["empty SQL"])
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except Exception as exc:  # noqa: BLE001 - fail closed on any parse problem
        return ValidationResult(False, [f"SQL parse failed: {type(exc).__name__}"])
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return ValidationResult(False, [f"expected exactly one statement, got {len(statements)}"])
    tree = statements[0]

    # SELECT-only, at the root and everywhere in the tree.
    root = tree
    if isinstance(root, exp.With):
        root = root.this
    if not isinstance(root, (exp.Select, exp.Union, exp.Subquery)):
        errors.append(f"only SELECT statements are allowed, got {type(tree).__name__}")
    for node_type in FORBIDDEN_NODES:
        if list(tree.find_all(node_type)):
            errors.append(f"forbidden construct: {node_type.__name__}")
    for func in tree.find_all((exp.Anonymous, exp.Func)):
        name = ""
        if isinstance(func, exp.Anonymous):
            name = (func.this or "").upper()
        elif func.sql() and "(" in func.sql():
            name = func.sql().split("(", 1)[0].strip().upper()
        if name in DENIED_FUNCTIONS:
            errors.append(f"denied function: {name}")
    if errors:
        return ValidationResult(False, errors)

    ctes = _cte_names(tree)
    tables = _referenced_tables(tree, ctes)
    if not tables:
        errors.append("no business table referenced")

    # table existence + role access
    for name in tables:
        info = catalog.table(name)
        if info is None:
            errors.append(f"unknown table: {name}")
            continue
        decision = check_table_access(role, name)
        if not decision.allowed:
            errors.append(decision.reason)

    # alias map for qualified column resolution
    alias_to_table: dict[str, str] = {}
    for table in tree.find_all(exp.Table):
        tname = table.name.lower()
        if tname in ctes:
            continue
        alias_to_table[tname] = tname
        if table.alias:
            alias_to_table[table.alias.lower()] = tname

    columns: list[tuple[str, str]] = []
    real_tables = [t for t in tables if catalog.table(t) is not None]
    for col in tree.find_all(exp.Column):
        col_name = col.name.lower()
        if not col_name or col_name == "*":
            continue
        qualifier = (col.table or "").lower()
        if qualifier:
            real = alias_to_table.get(qualifier, qualifier)
            if real in ctes:
                continue
            info = catalog.table(real)
            if info is None:
                continue  # unknown table already reported
            if not info.has_column(col_name):
                errors.append(f"unknown column: {real}.{col_name}")
                continue
            decision = check_column_access(role, real, col_name)
            if not decision.allowed:
                errors.append(decision.reason)
            columns.append((real, col_name))
        else:
            # unqualified: must exist in at least one referenced table, and
            # must not be denied in every table that carries it.
            carriers = [t for t in real_tables if catalog.table(t).has_column(col_name)]  # type: ignore[union-attr]
            if not carriers:
                errors.append(f"unknown column: {col_name}")
                continue
            index = load_catalog_index()
            if all(index.is_hard_denied(t, col_name) for t in carriers):
                errors.append(f"column {col_name} is credential/token material: denied for all roles")
                continue
            if role != Role.admin and all(
                index.is_hard_denied(t, col_name) or index.is_sensitive(t, col_name) for t in carriers
            ):
                errors.append(f"column {col_name} is sensitive: denied for role {role.value}")
                continue
            columns.append((carriers[0], col_name))

    # LIMIT guardrail
    for limit in tree.find_all(exp.Limit):
        expr = limit.expression
        if expr is not None:
            try:
                value = int(expr.name)
                if value > MAX_LIMIT:
                    errors.append(f"LIMIT {value} exceeds maximum {MAX_LIMIT}")
            except (TypeError, ValueError):
                errors.append("LIMIT must be a literal integer")

    return ValidationResult(ok=not errors, errors=errors, tables=tables, columns=columns)
