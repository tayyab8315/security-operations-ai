"""Conservative physical relationship checks and independently confirmed count rules.

CTE/derived lineage needs a separate validator; a column equality on a derived
source does not prove a correct relationship. Non-FK joins need approved metadata.
"""
from __future__ import annotations
import re
from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope


def conjuncts(node):
    if isinstance(node, exp.Paren):
        return conjuncts(node.this)
    if isinstance(node, exp.And):
        return conjuncts(node.this) + conjuncts(node.expression)
    return [node]


def key_pairs(catalog, left, right):
    candidates = []
    for source, target, reverse in ((left, right, False), (right, left, True)):
        info = catalog.table(source)
        if not info:
            continue
        for group in info.foreign_key_groups or [[fk] for fk in info.foreign_keys]:
            if all(fk["referenced_table"] == target for fk in group):
                pairs = {(fk["column"], fk["referenced_column"]) for fk in group}
                candidates.append({(b, a) for a, b in pairs} if reverse else pairs)
    if left == right:
        info = catalog.table(left)
        if info and info.primary_key:
            candidates.append({(c, c) for c in info.primary_key})
    return candidates


def join_errors(tree, catalog):
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression, exp.Select):
            continue
        sources = {alias.lower(): source for alias, (_, source) in scope.selected_sources.items()}
        physical = {alias: source.name.lower() for alias, source in sources.items()
                    if isinstance(source, exp.Table)}
        joins = scope.expression.args.get("joins") or []
        prior = set(sources) - {j.this.alias_or_name.lower() for j in joins}
        for join in joins:
            right = join.this.alias_or_name.lower()
            on = join.args.get("on")
            using = join.args.get("using") or []
            if str(join.args.get("kind") or "").upper() == "CROSS" or (on is None and not using):
                errors.append("Cartesian or unqualified JOIN is not allowed")
                prior.add(right)
                continue
            matches = False
            for left in sorted(prior):
                pairs = set()
                if using and len(prior) == 1:
                    pairs.update((c.name.lower(), c.name.lower()) for c in using)
                for p in conjuncts(on):
                    if not isinstance(p, exp.EQ):
                        continue
                    a, b = p.this, p.expression
                    if not isinstance(a, exp.Column) or not isinstance(b, exp.Column):
                        continue
                    if (a.table.lower(), b.table.lower()) == (left, right):
                        pairs.add((a.name.lower(), b.name.lower()))
                    elif (a.table.lower(), b.table.lower()) == (right, left):
                        pairs.add((b.name.lower(), a.name.lower()))
                if left in physical and right in physical:
                    matches |= any(required <= pairs for required in
                                   key_pairs(catalog, physical[left], physical[right]))
                else:
                    # Existing scope validation verifies columns. Do not claim
                    # that this fallback verifies the derived relationship.
                    matches |= bool(pairs)
            if not matches:
                errors.append(f"JOIN for {right} lacks a complete declared key relationship or derived-source equality")
            prior.add(right)
    return errors


def confirmed_count_errors(question, sql):
    q = " ".join(re.findall(r"[^\W]+", question.casefold()))
    rules = {
        "how many active guards are there": {"role_id": 3, "status": 1},
        "how many active guards": {"role_id": 3, "status": 1},
        "count active guards": {"role_id": 3, "status": 1},
        "how many active employees are there": {"status": 1},
        "how many active employees": {"status": 1},
        "count active employees": {"status": 1},
    }
    required = rules.get(q)
    if required is None:
        return []
    tree = parse_one(sql, read="mysql")
    if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1:
        return ["confirmed simple count requires a direct SELECT"]
    sources = list(tree.find_all(exp.Table))
    if len(sources) != 1 or sources[0].name.lower() != "users":
        return ["confirmed simple count must use users without multiplying joins"]
    if len(tree.expressions) != 1:
        return ["confirmed simple count requires one count projection"]
    projection = tree.expressions[0]
    if isinstance(projection, exp.Alias):
        projection = projection.this
    if not isinstance(projection, exp.Count) or not isinstance(projection.this, exp.Star):
        return ["confirmed simple count requires COUNT(*)"]
    if any(tree.args.get(k) is not None for k in ("group", "having", "limit", "offset")):
        return ["confirmed simple count cannot contain grouping or limits"]
    where = tree.args.get("where")
    found = {}
    for p in conjuncts(where.this) if where else []:
        if not isinstance(p, exp.EQ):
            return ["confirmed simple count has an unexpected predicate"]
        for col, lit in ((p.this, p.expression), (p.expression, p.this)):
            if isinstance(col, exp.Column) and isinstance(lit, exp.Literal) and not lit.is_string:
                if col.name.lower() in required and lit.name == str(required[col.name.lower()]):
                    found[col.name.lower()] = int(lit.name)
                    break
        else:
            return ["confirmed simple count has an unexpected filter"]
    return [] if found == required else ["confirmed count requires all approved business filters"]
