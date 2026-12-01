"""Conservative physical relationship checks and independently confirmed count rules.

CTE/derived lineage needs a separate validator; a column equality on a derived
source does not prove a correct relationship. Non-FK joins need approved metadata.
"""
from __future__ import annotations
import re
from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope
from app.semantic_layer.metrics import METRICS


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
    return _validate_simple_count(required, sql)


def semantic_count_errors(metric, sql):
    """Confirmed scalar metrics are selected semantically, not by exact wording."""
    rule = METRICS.get(metric)
    if not rule:
        return []
    if metric == "deployed_guard_count":
        return _validate_deployed_count(sql)
    return _validate_simple_count(rule["filters"], sql)


def _validate_simple_count(required, sql):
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


def fanout_errors(tree, catalog):
    """Reject an obvious parent-level SUM/AVG across nonunique direct FK children.

    Conservative check on direct physical aliases only. Derived preaggregated
    sources and general multihop cardinality need separate lineage analysis.
    """
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression, exp.Select):
            continue
        physical = {a.lower(): source.name.lower()
                    for a, (_, source) in scope.selected_sources.items()
                    if isinstance(source, exp.Table)}
        if len(physical) < 2:
            continue
        multiplying = set()
        for child, child_name in physical.items():
            info = catalog.table(child_name)
            if not info:
                continue
            for group in info.foreign_key_groups or [[fk] for fk in info.foreign_keys]:
                cols = {fk["column"] for fk in group}
                unique = bool(info.primary_key) and set(info.primary_key) <= cols
                unique |= len(cols) == 1 and any(
                    c.name in cols and c.key == "UNI" for c in info.columns
                )
                if unique:
                    continue
                for parent, parent_name in physical.items():
                    if parent == child or not all(fk["referenced_table"] == parent_name for fk in group):
                        continue
                    required = {(fk["column"], fk["referenced_column"]) for fk in group}
                    for join in scope.expression.args.get("joins") or []:
                        if join.this.alias_or_name.lower() not in (child, parent):
                            continue
                        found = set()
                        for p in conjuncts(join.args.get("on")):
                            if isinstance(p, exp.EQ) and isinstance(p.this, exp.Column) and isinstance(p.expression, exp.Column):
                                a, b = p.this, p.expression
                                if (a.table.lower(), b.table.lower()) == (child, parent):
                                    found.add((a.name.lower(), b.name.lower()))
                                elif (a.table.lower(), b.table.lower()) == (parent, child):
                                    found.add((b.name.lower(), a.name.lower()))
                        if required <= found:
                            multiplying.add(parent)
        for node in scope.expression.walk():
            if not isinstance(node, (exp.Sum, exp.Avg)):
                continue
            if node.find_ancestor(exp.Select) is not scope.expression:
                continue
            if any(c.table.lower() in multiplying for c in node.find_all(exp.Column)):
                errors.append("parent aggregate may be multiplied by child rows; preaggregate or use EXISTS")
    return errors


def synthetic_status_errors(sql, synthetic_columns):
    """Fail closed on use of placeholder status as a business answer.
    Resolve physical aliases per scope; unqualified status is rejected when
    a placeholder-status source is present. Counts without status remain valid.
    """
    tree = parse_one(sql, read="mysql")
    for scope in traverse_scope(tree):
        aliases = {alias.lower(): source.name.lower() for alias, source in scope.sources.items()
                   if isinstance(source, exp.Table)}
        candidates = {alias for alias, name in aliases.items() if name + ".status" in synthetic_columns}
        if not candidates:
            continue
        for clause in [scope.expression.args.get(k) for k in ("where", "having", "group", "qualify", "order")] + list(scope.expression.args.get("joins") or []) + list(scope.expression.expressions):
            if clause is None:
                continue
            for col in clause.find_all(exp.Column):
                if col.name.lower() == "status" and (not col.table or col.table.lower() in candidates):
                    return ["Synthetic placeholder status has no confirmed business meaning"]
    return []


def _validate_deployed_count(sql):
    """Conservative accepted shape for unrestricted deployed guard count."""
    tree = parse_one(sql, read="mysql")
    if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1:
        return ["Confirmed deployed count requires one direct SELECT with a distinct eligible guard key"]
    physical = {t.alias_or_name.lower(): t.name.lower() for t in tree.find_all(exp.Table)}
    if sorted(physical.values()) != ["shift_assignments", "users"] or len(tree.expressions) != 1:
        return ["Confirmed deployed count requires only users and shift_assignments"]
    if any(tree.args.get(k) is not None for k in ("group", "having", "limit", "offset")):
        return ["Confirmed deployed count cannot contain grouping or limits"]
    joins = tree.args.get("joins") or []
    if len(joins) != 1 or str(joins[0].args.get("side") or "").upper() in ("LEFT", "RIGHT", "FULL"):
        return ["Confirmed deployed count requires an inner eligibility join"]
    projection = tree.expressions[0]
    if isinstance(projection, exp.Alias):
        projection = projection.this
    user_alias = next(a for a, name in physical.items() if name == "users")
    if not isinstance(projection, exp.Count) or not isinstance(projection.this, exp.Distinct):
        return ["Confirmed deployed count requires COUNT(DISTINCT users.user_id)"]
    cols = projection.this.expressions
    if len(cols) != 1 or not isinstance(cols[0], exp.Column) or cols[0].table.lower() != user_alias or cols[0].name.lower() != "user_id":
        return ["Count the eligible users.user_id"]
    required = {("users", "role_id", "3"), ("users", "status", "1"),
                ("shift_assignments", "status", "deployed")}
    found = set()
    relationship = False
    where = tree.args.get("where")
    for predicate in (conjuncts(where.this) if where else []) + conjuncts(joins[0].args.get("on")):
        if not isinstance(predicate, exp.EQ):
            return ["Unexpected predicate in unrestricted deployed count"]
        a, b = predicate.this, predicate.expression
        if isinstance(a, exp.Column) and isinstance(b, exp.Column):
            if {physical.get(a.table.lower()), physical.get(b.table.lower())} == {"users", "shift_assignments"} and a.name.lower() == b.name.lower() == "user_id":
                relationship = True
                continue
            return ["Unexpected relationship filter in deployed count"]
        col, lit = (a, b) if isinstance(a, exp.Column) else (b, a)
        if not isinstance(col, exp.Column) or not isinstance(lit, exp.Literal):
            return ["Unexpected deployed count filter"]
        key = (physical.get(col.table.lower()), col.name.lower(), lit.name)
        if key not in required:
            return ["Unexpected deployed count filter"]
        found.add(key)
    return [] if found == required and relationship else ["Missing confirmed deployed guard eligibility filters or relationship"]


def aggregate_lineage_errors(tree, catalog):
    """Conservative direct physical FK count check for filtered LEFT JOINs.

    Does not claim complete derived-table or CTE lineage.
    """
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression, exp.Select):
            continue
        physical = {a.lower(): source.name.lower()
                    for a, (_, source) in scope.selected_sources.items()
                    if isinstance(source, exp.Table)}
        for join in scope.expression.args.get("joins") or []:
            right = join.this.alias_or_name.lower()
            if str(join.args.get("side") or "").upper() != "LEFT" or right not in physical:
                continue
            predicates = conjuncts(join.args.get("on"))
            pairs = []
            for pred in predicates:
                if isinstance(pred, exp.EQ) and isinstance(pred.this, exp.Column) and isinstance(pred.expression, exp.Column):
                    a, b = pred.this, pred.expression
                    if b.table.lower() == right:
                        a, b = b, a
                    if a.table.lower() == right and b.table.lower() in physical and b.table.lower() != right:
                        pairs.append((a, b))
            if not pairs:
                continue
            if not any(any(col.table.lower() == right for col in pred.find_all(exp.Column))
                       and not (isinstance(pred, exp.EQ) and isinstance(pred.this, exp.Column)
                                and isinstance(pred.expression, exp.Column)
                                and any((pred.this == a and pred.expression == b) or (pred.this == b and pred.expression == a) for a,b in pairs))
                       for pred in predicates if pred is not None):
                continue
            for target, foreign in pairs:
                info = catalog.table(physical[right])
                if not info or target.name.lower() not in info.primary_key:
                    continue
                for count in scope.expression.find_all(exp.Count):
                    if count.find_ancestor(exp.Select) is not scope.expression:
                        continue
                    operand = count.this
                    if isinstance(operand, exp.Distinct) and len(operand.expressions) == 1:
                        operand = operand.expressions[0]
                    if isinstance(operand, exp.Column) and operand.table.lower() == foreign.table.lower() and operand.name.lower() == foreign.name.lower():
                        errors.append("Filtered LEFT JOIN count can bypass eligibility; count the joined entity key instead, or isolate an independent metric in a separate aggregation")
    return errors
