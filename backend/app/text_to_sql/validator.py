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
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

from app.auth.permissions import check_column_access, check_table_access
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
    "IS_FREE_LOCK", "IS_USED_LOCK", "RELEASE_ALL_LOCKS", "MASTER_POS_WAIT", "WAIT_FOR_EXECUTED_GTID_SET",
    "LAST_INSERT_ID", "FOUND_ROWS", "ROW_COUNT", "CONNECTION_ID", "CURRENT_USER", "SYSTEM_USER", "SESSION_USER", "USER",
}


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    columns: list[tuple[str, str]] = field(default_factory=list)  # (table, column)


def validate_sql(sql: str, role: Role, catalog: Catalog | None = None) -> ValidationResult:
    catalog = catalog or load_catalog()
    errors: list[str] = []
    if not sql or not sql.strip():
        return ValidationResult(False, ["empty SQL"])
    # MariaDB/MySQL executable comments and optimizer hints can change
    # server behavior without surviving AST parsing. Reject these marker
    # sequences conservatively, even in literals; no normalization/rewrite
    # of the statement that will actually execute.
    if any(marker in sql.lower() for marker in ("/*!","/*m!","/*+")):
        return ValidationResult(False, ["executable SQL comments and optimizer hints are forbidden"])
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
    # Reject session variables, assignment expressions and locking reads.
    # Check class names to remain compatible with the pinned parser's AST.
    for node in tree.walk():
        if type(node).__name__ in {"Parameter", "SessionParameter", "PropertyEQ", "Lock"}:
            errors.append("session variables, assignments and locking reads are forbidden")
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

    # Projection wildcards bypass per-column authorization. COUNT(*) is
    # a row count, not a request to disclose every column.
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count) or star.parent.this is not star:
            errors.append("projection wildcards are forbidden; name permitted columns explicitly")
    for table in tree.find_all(exp.Table):
        if table.db or table.catalog or not isinstance(table.this, exp.Identifier):
            errors.append("external databases and non-identifier table sources are forbidden")
    tables: list[str] = []
    columns: list[tuple[str, str]] = []
    if errors:
        return ValidationResult(False, errors)

    # Resolve each physical source within its own scope. Global alias maps
    # cannot distinguish aliases shadowed by CTEs or nested SELECTs.
    try:
        scopes = list(traverse_scope(tree))
        for scope in scopes:
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    name = source.name.lower()
                    if name not in tables:
                        tables.append(name)
                elif not isinstance(source, Scope):
                    errors.append("unsupported table source")
    except Exception:
        return ValidationResult(False, ["could not resolve SQL table scopes"])
    if not tables:
        errors.append("no business table referenced")
    schema = {}
    for name in tables:
        info = catalog.table(name)
        if info is None:
            errors.append(f"unknown table: {name}")
            continue
        decision = check_table_access(role, name)
        if not decision.allowed:
            errors.append(decision.reason)
        schema[name] = {c.name: "UNKNOWN" for c in info.columns}
    if errors:
        return ValidationResult(False, errors, tables)

    # Qualify a COPY solely for validation; execute the original SQL.
    # Ambiguous/unknown columns must not be guessed or silently skipped.
    try:
        resolved = qualify(tree.copy(), dialect="mysql", schema=schema,
                           validate_qualify_columns=True, quote_identifiers=False)
        for scope in traverse_scope(resolved):
            for col in scope.columns:
                qualifier = col.table
                if not qualifier:
                    errors.append(f"unresolved column: {col.name}")
                    continue
                current = scope
                source = None
                while current is not None:
                    if qualifier in current.sources:
                        source = current.sources[qualifier]
                        break
                    current = current.parent
                if isinstance(source, Scope):
                    # Its physical input columns are independently checked
                    # when that scope is visited.
                    continue
                if not isinstance(source, exp.Table):
                    errors.append(f"unresolved column source: {qualifier}.{col.name}")
                    continue
                name = source.name.lower()
                column = col.name.lower()
                info = catalog.table(name)
                if info is None or not info.has_column(column):
                    errors.append(f"unknown column: {name}.{column}")
                    continue
                decision = check_column_access(role, name, column)
                if not decision.allowed:
                    errors.append(decision.reason)
                columns.append((name, column))
    except Exception as exc:
        return ValidationResult(False, [f"unknown column or unresolved SQL scope: {type(exc).__name__}"], tables)

    from app.text_to_sql.correctness import join_errors, fanout_errors
    try:
        errors.extend(join_errors(resolved, catalog))
        errors.extend(fanout_errors(resolved, catalog))
        from app.text_to_sql.grain import sibling_fanout_errors, derived_measure_fanout_errors
        errors.extend(sibling_fanout_errors(resolved, catalog))
        errors.extend(derived_measure_fanout_errors(resolved, catalog))
    except Exception:
        errors.append("could not verify JOIN relationships")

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
