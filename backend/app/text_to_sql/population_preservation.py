"""Conservative proof of join-induced root-row preservation.

Cardinality (at most one) is not completeness (at least one). This proof
never assumes a declared foreign key guarantees an actual matching row.
"""
from __future__ import annotations

from sqlglot import exp
from sqlglot.optimizer.scope import Scope


def preserves_root_on_joins(scope, rule, seen=None):
    """Prove the population starts at its root and optional joins preserve it.

    Supported: a physical root followed only by LEFT joins, or a direct
    projection chain over such a root. Root-only WHERE predicates are
    permitted; any post-join predicate referencing optional aliases,
    subqueries in WHERE, HAVING, LIMIT, or OFFSET is unproved. This checks
    join preservation, not correctness of root filters or output grain.
    """
    seen = set() if seen is None else seen
    if id(scope) in seen or rule.related is not None:
        return False
    seen.add(id(scope))
    query = scope.expression
    if not isinstance(query, exp.Select):
        return False
    if any(query.args.get(key) is not None for key in ("having", "limit", "offset", "qualify")):
        return False
    sources = {alias.lower(): source for alias, (_, source) in scope.selected_sources.items()}
    joins = query.args.get("joins") or []
    joined = [join.this.alias_or_name.lower() for join in joins]
    if len(set(joined)) != len(joined) or not set(joined).issubset(sources):
        return False
    roots = set(sources) - set(joined)
    if len(roots) != 1:
        return False
    anchor = next(iter(roots))
    source = sources[anchor]
    if isinstance(source, exp.Table):
        if source.name.lower() != rule.table:
            return False
    elif isinstance(source, Scope) and isinstance(source.expression, exp.Select):
        inner = source.expression
        if any(inner.args.get(k) is not None for k in ("group", "distinct")):
            return False
        if not all(isinstance(p.this if isinstance(p, exp.Alias) else p, exp.Column)
                   for p in inner.selects):
            return False
        if not preserves_root_on_joins(source, rule, seen):
            return False
    else:
        return False

    for join in joins:
        if str(join.args.get("side") or "").upper() != "LEFT":
            return False
        if join.args.get("on") is None or join.args.get("method"):
            return False
    where = query.args.get("where")
    if where is not None:
        if any(where.find_all(exp.Select, exp.Subquery)):
            return False
        if any(column.table.lower() != anchor for column in where.find_all(exp.Column)):
            return False
    return True
