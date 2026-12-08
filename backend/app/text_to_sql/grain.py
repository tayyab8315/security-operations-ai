"""Conservative key/grain analysis of qualified SELECT scopes.

A key describes *at most one* row per tuple, not row completeness.
No inferred business joins, permissions, or general equivalence proof.
"""
from __future__ import annotations
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope


def _and(node):
    if isinstance(node, exp.Paren):
        return _and(node.this)
    if isinstance(node, exp.And):
        return _and(node.this) + _and(node.expression)
    return [node] if node is not None else []


def _direct(column):
    return (column.table.lower(), column.name.lower()) if isinstance(column, exp.Column) and column.table else None


def _sources(scope):
    return {a.lower(): s for a, (_, s) in scope.selected_sources.items()}


def _equalities(join):
    result = []
    for p in _and(join.args.get("on")):
        if isinstance(p, exp.EQ):
            left, right = _direct(p.this), _direct(p.expression)
            if left and right:
                result.append((left,right))
    return result


def _key_sets(source, catalog, seen):
    if isinstance(source, exp.Table):
        info = catalog.table(source.name)
        if not info:
            return []
        keys = [frozenset(info.primary_key)] if info.primary_key else []
        keys.extend(frozenset(key) for key in info.unique_keys)
        return keys
    if not isinstance(source, Scope) or not isinstance(source.expression, exp.Select) or id(source) in seen:
        return []
    seen = seen | {id(source)}
    query = source.expression
    projections = query.selects
    names = [p.alias_or_name.lower() for p in projections]
    if any(not n for n in names) or len(set(names)) != len(names):
        return []
    # A grouped result is unique by the complete projected grouping tuple.
    # A global aggregate is scalar; windows, rollups and grouping sets
    # do not establish that property.
    group = query.args.get("group")
    projected = {}
    for p,n in zip(projections,names):
        operand = p.this if isinstance(p, exp.Alias) else p
        col = _direct(operand)
        if col:
            projected[col] = n
    if group is not None:
        if any(v for k,v in group.args.items() if k != "expressions"):
            return []
        cols = [_direct(c) for c in group.expressions]
        return [frozenset(projected[c] for c in cols)] if cols and all(c in projected for c in cols) else []
    if query.args.get("distinct"):
        return [frozenset(names)]
    if projections and all(isinstance(p.this if isinstance(p, exp.Alias) else p, exp.AggFunc) for p in projections):
        return [frozenset()]
    # A single-source direct projection preserves its source key.
    sources = _sources(source)
    if len(sources) != 1 or query.args.get("joins"):
        return []
    alias, inner = next(iter(sources.items()))
    return [frozenset(projected[(alias,c)] for c in key) for key in _key_sets(inner,catalog,seen)
            if all((alias,c) in projected for c in key)]


def at_most_one(scope, anchor, catalog):
    """Prove each joined source has <=1 match per anchored input row.

    Only mandatory equality to a complete source key is used. This does
    not prove that an inner join preserves all rows of the anchor.
    """
    sources = _sources(scope)
    if anchor not in sources:
        return False
    joins = scope.expression.args.get("joins") or []
    if any(str(j.args.get("side") or "").upper() in ("RIGHT","FULL") for j in joins):
        return False
    covered = {anchor}
    edges = []
    for join in joins:
        right = join.this.alias_or_name.lower()
        # Only use ON equality between the joined table and an earlier
        # source, not a sibling clause or arbitrary WHERE equality.
        edges.extend((a,b) for a,b in _equalities(join) if right in (a[0],b[0]))
    while True:
        before = len(covered)
        for alias, source in sources.items():
            if alias in covered:
                continue
            matched = {a[1] for x,y in edges for a,b in ((x,y),(y,x))
                       if a[0] == alias and b[0] in covered}
            if any(key <= matched for key in _key_sets(source,catalog,set())):
                covered.add(alias)
        if len(covered) == before:
            return covered == set(sources)


def projection_origin(node, scope, seen=None):
    """Trace direct projected columns through simple derived aliases."""
    seen = set() if seen is None else seen
    col = _direct(node)
    if not col or (id(scope),col) in seen:
        return None
    seen.add((id(scope),col))
    source = _sources(scope).get(col[0])
    if isinstance(source,exp.Table):
        return (source.name.lower(),col[1])
    if isinstance(source,Scope) and isinstance(source.expression,exp.Select):
        matches = [p for p in source.expression.selects if p.alias_or_name.lower() == col[1]]
        if len(matches) == 1:
            p = matches[0]
            return projection_origin(p.this if isinstance(p,exp.Alias) else p,source,seen)
    return None


def sibling_fanout_errors(tree,catalog):
    """Catch demonstrable sibling-child fanout and reaggregation of derived keys.

    Do not reject arbitrary unknown shapes here; typed obligations can
    require stricter proof. Preserve DISTINCT counts and isolated aggregates.
    """
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression,exp.Select):
            continue
        sources = _sources(scope)
        joins = scope.expression.args.get("joins") or []
        siblings = {}
        for join in joins:
            child = join.this.alias_or_name.lower()
            source = sources.get(child)
            if not isinstance(source,exp.Table):
                continue
            info = catalog.table(source.name)
            if not info:
                continue
            eq = set(_equalities(join))
            for parent, target in sources.items():
                if parent == child or not isinstance(target,exp.Table):
                    continue
                for group in info.foreign_key_groups or [[fk] for fk in info.foreign_keys]:
                    if not group or not all(fk["referenced_table"] == target.name.lower() for fk in group):
                        continue
                    keys = frozenset(fk["column"] for fk in group)
                    if any(key <= keys for key in _key_sets(source,catalog,set())):
                        continue
                    pairs = [((child,fk["column"]),(parent,fk["referenced_column"])) for fk in group]
                    if all((a,b) in eq or (b,a) in eq for a,b in pairs):
                        siblings.setdefault(parent,set()).add(child)
        multiplied = set().union(*(children for children in siblings.values() if len(children)>1))
        for node in scope.expression.find_all(exp.Sum,exp.Avg,exp.Count):
            if node.find_ancestor(exp.Select) is not scope.expression or isinstance(node.this,exp.Distinct):
                continue
            col = _direct(node.this)
            if col and col[0] in multiplied:
                errors.append("sibling child aggregate may be multiplied; preaggregate independent measures")
    return list(dict.fromkeys(errors))


def _grouped_measure(source, name):
    """Recognize an ordinary aggregate projected by a grouped source."""
    if not isinstance(source, Scope) or not isinstance(source.expression, exp.Select):
        return False
    group = source.expression.args.get("group")
    if group is None or any(v for k, v in group.args.items() if k != "expressions"):
        return False
    matches = [p for p in source.expression.selects if p.alias_or_name.lower() == name]
    if len(matches) != 1:
        return False
    node = matches[0].this if isinstance(matches[0], exp.Alias) else matches[0]
    return isinstance(node, (exp.Sum, exp.Count, exp.Avg, exp.Min, exp.Max))


def _physical_fk_expansion(scope, anchor, catalog):
    """Find a reachable declared nonunique FK child outside the key closure.

    Follow only mandatory ON equalities over declared complete FK groups.
    This is a possible multiplicity witness, not proof of actual row counts.
    """
    sources = _sources(scope)
    covered = {anchor}
    edges = []
    for join in scope.expression.args.get("joins") or []:
        if str(join.args.get("side") or "").upper() not in ("", "LEFT", "INNER"):
            return False
        right = join.this.alias_or_name.lower()
        edges.extend((a, b) for a, b in _equalities(join)
                     if right in (a[0], b[0]) and a[0] != b[0])
    # Same complete-key closure as at_most_one; do not equate a
    # single column of a composite key with a unique row.
    while True:
        before = len(covered)
        for alias, source in sources.items():
            if alias in covered:
                continue
            matched = {a[1] for x, y in edges for a, b in ((x,y),(y,x))
                       if a[0] == alias and b[0] in covered}
            if any(key <= matched for key in _key_sets(source, catalog, set())):
                covered.add(alias)
        if before == len(covered):
            break
    for child, source in sources.items():
        if child in covered or not isinstance(source, exp.Table):
            continue
        info = catalog.table(source.name)
        if info is None:
            continue
        for group in info.foreign_key_groups or [[fk] for fk in info.foreign_keys]:
            if not group:
                continue
            keys = {fk["column"] for fk in group}
            if any(key <= keys for key in _key_sets(source,catalog,set())):
                continue
            for parent in covered:
                target = sources[parent]
                if not isinstance(target, exp.Table):
                    continue
                if not all(fk["referenced_table"] == target.name.lower() for fk in group):
                    continue
                pairs = [((child,fk["column"]),(parent,fk["referenced_column"])) for fk in group]
                if all((a,b) in edges or (b,a) in edges for a,b in pairs):
                    return True
    return False


def derived_measure_fanout_errors(tree, catalog):
    """Detect re-summing a grouped measure after a reachable FK expansion.

    Only simple outer SUM/AVG of a directly projected aggregate is checked.
    DISTINCT, window aggregates and grouping by a different source are
    left to typed obligations and independent review. A complete key proof
    prevents rejection of safe many-to-one joins.
    """
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression, exp.Select):
            continue
        sources = _sources(scope)
        if len(sources) < 2:
            continue
        group = scope.expression.args.get("group")
        for node in scope.expression.find_all(exp.Sum, exp.Avg):
            if node.find_ancestor(exp.Select) is not scope.expression or node.find_ancestor(exp.Window):
                continue
            col = _direct(node.this)
            if not col or not _grouped_measure(sources.get(col[0]), col[1]):
                continue
            anchor = col[0]
            if group is not None:
                # Only same/coarser grain of the aggregated source.
                # Other grouping dimensions may intentionally allocate a
                # measure to multiple distinct groups.
                if any(not _direct(c) or _direct(c)[0] != anchor for c in group.expressions):
                    continue
            if at_most_one(scope, anchor, catalog):
                continue
            if _physical_fk_expansion(scope, anchor, catalog):
                errors.append("derived aggregate may be multiplied by related rows; aggregate at its original grain before joining")
    return list(dict.fromkeys(errors))


def result_grain_errors(result, indices):
    """Detect duplicate explicit output keys without claiming completeness."""
    if not indices:
        return []
    if any(i < 0 or i >= len(result.columns) for i in indices):
        return ["Explicit output grain columns are missing"]
    import json
    seen = set()
    for row in result.rows:
        try:
            key = json.dumps([row[result.columns[i]] for i in indices], ensure_ascii=False, sort_keys=True)
        except (TypeError, KeyError, ValueError):
            return ["Explicit output grain could not be compared"]
        if key in seen:
            return ["Duplicate rows at the requested output grain; preaggregate or correct JOIN cardinality"]
        seen.add(key)
    return []
