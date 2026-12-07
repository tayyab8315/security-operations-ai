"""Conservative physical relationship checks and independently confirmed count rules.

CTE/derived lineage needs a separate validator; a column equality on a derived
source does not prove a correct relationship. Non-FK joins need approved metadata.
"""
from __future__ import annotations
import re
from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope
from app.semantic_layer.metrics import METRICS
from app.company.registry import get_company_profile
from app.company.entity_rules import get_entity_rules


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
                    from app.text_to_sql.grain import projection_origin
                    # If both sides trace to physical columns, demand a
                    # complete declared relationship. Unknown expressions
                    # remain advisory-review cases, not proven relationships.
                    origins = {}
                    unresolved = False
                    for a,b in pairs:
                        x = projection_origin(exp.column(a,table=left),scope)
                        y = projection_origin(exp.column(b,table=right),scope)
                        if x is None or y is None:
                            unresolved = True
                            continue
                        origins.setdefault((x[0],y[0]),set()).add((x[1],y[1]))
                    if origins:
                        matches |= any(required <= actual for (t,u),actual in origins.items()
                                       for required in key_pairs(catalog,t,u))
                    elif unresolved:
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


def semantic_count_errors(metric, sql, *, entity_rules=None, metric_entities=None):
    """Exact unrestricted scalar count checks from approved entity metadata."""
    if metric is None:
        return []
    rules = get_entity_rules() if entity_rules is None else entity_rules
    mapping = get_company_profile().metric_entities if metric_entities is None else metric_entities
    if metric not in mapping or mapping[metric] not in rules:
        return ["unregistered confirmed count metric"]
    return _validate_entity_count(rules[mapping[metric]], sql)


def _validate_entity_count(rule, sql):
    """Independent accepted AST shape; no SQL text equality or example matching."""
    try:
        tree = parse_one(sql, read="mysql")
        if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1:
            return ["confirmed metric requires a direct SELECT"]
        if len(tree.expressions) != 1 or any(tree.args.get(k) is not None
            for k in ("group", "having", "limit", "offset", "qualify", "with", "with_")):
            return ["confirmed metric requires one unrestricted scalar projection"]
        physical = {t.alias_or_name.lower(): t.name.lower() for t in tree.find_all(exp.Table)}
        expected = [rule.table] + ([rule.related.table] if rule.related else [])
        if sorted(physical.values()) != sorted(expected):
            return ["confirmed metric uses unexpected tables"]
        joins = tree.args.get("joins") or []
        if len(joins) != int(rule.related is not None) or any(
            str(j.args.get("side") or "").upper() in ("LEFT", "RIGHT", "FULL") or
            str(j.args.get("kind") or "").upper() in ("CROSS", "SEMI", "ANTI")
            for j in joins):
            return ["confirmed metric uses unexpected joins"]
        root_alias = next(a for a,t in physical.items() if t == rule.table)
        projection = tree.expressions[0]
        if isinstance(projection, exp.Alias):
            projection = projection.this
        if not isinstance(projection, exp.Count):
            return ["confirmed metric requires COUNT"]
        operand = projection.this
        if not rule.related and not isinstance(operand, exp.Star):
            return ["confirmed metric requires COUNT(*)"]
        if rule.related:
            if not isinstance(operand, exp.Distinct) or len(operand.expressions) != 1:
                return ["confirmed related metric requires distinct entity key"]
            key = operand.expressions[0]
            if not isinstance(key, exp.Column) or key.table.lower() != root_alias or key.name.lower() != rule.key:
                return ["confirmed related metric requires the eligible entity key"]
        required = {(root_alias,c,isinstance(v,str),str(v)) for c,v in rule.filters.items()}
        relation = None
        if rule.related:
            child_alias = next(a for a,t in physical.items() if t == rule.related.table)
            required |= {(child_alias,c,isinstance(v,str),str(v)) for c,v in rule.related.filters.items()}
            relation = {(root_alias,rule.key),(child_alias,rule.related.foreign_key)}
        found = set()
        relationship_found = False
        where = tree.args.get("where")
        predicates = conjuncts(where.this) if where else []
        for join in joins:
            on = join.args.get("on")
            if on is None or join.args.get("using"):
                return ["confirmed metric requires an explicit key relationship"]
            predicates.extend(conjuncts(on))
        for predicate in predicates:
            if not isinstance(predicate, exp.EQ):
                return ["confirmed metric has an unexpected predicate"]
            a,b = predicate.this,predicate.expression
            if isinstance(a,exp.Column) and isinstance(b,exp.Column):
                if relation is None or {(a.table.lower(),a.name.lower()),(b.table.lower(),b.name.lower())} != relation:
                    return ["confirmed metric has an unexpected relationship"]
                relationship_found = True
                continue
            col,lit = (a,b) if isinstance(a,exp.Column) else (b,a)
            if not isinstance(col,exp.Column) or not isinstance(lit,exp.Literal):
                return ["confirmed metric has an unexpected filter"]
            alias = col.table.lower() or (root_alias if not rule.related else "")
            key = (alias,col.name.lower(),bool(lit.is_string),lit.name)
            if key not in required:
                return ["confirmed metric has an unexpected filter"]
            found.add(key)
        if found != required or (relation is not None and not relationship_found):
            return ["confirmed metric is missing required filters or relationship"]
        return []
    except (ValueError, TypeError, KeyError, AttributeError, StopIteration):
        return ["confirmed metric shape unresolved"]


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
                unique |= any(set(key) <= cols for key in info.unique_keys)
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


def aggregate_lineage_errors(tree, catalog):
    """Conservative direct physical FK count and bare measure check for filtered LEFT JOINs.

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


def filtered_measure_errors(tree, catalog):
    """Find ambiguous bare SUM/AVG over a child before a filtered parent lookup.

    An ON predicate on a later nullable lookup does not restrict the measure
    input. Require a conditional measure, a mandatory match, or isolated
    aggregation. Independent measures may be isolated rather than silently
    changing their population. This is a conservative shape check, not a
    general proof of requested filter semantics.
    """
    errors = []
    for scope in traverse_scope(tree):
        if not isinstance(scope.expression, exp.Select):
            continue
        sources = {a.lower(): s.name.lower() for a, (_, s) in scope.selected_sources.items()
                   if isinstance(s, exp.Table)}
        for join in scope.expression.args.get("joins") or []:
            right = join.this.alias_or_name.lower()
            if right not in sources or str(join.args.get("side") or "").upper() != "LEFT":
                continue
            predicates = conjuncts(join.args.get("on"))
            for left, name in sources.items():
                if left == right:
                    continue
                info = catalog.table(name)
                target = catalog.table(sources[right])
                if not info or not target or not target.primary_key:
                    continue
                groups = info.foreign_key_groups or [[fk] for fk in info.foreign_keys]
                for group in groups:
                    if not group or not all(fk["referenced_table"] == sources[right] for fk in group):
                        continue
                    if {fk["referenced_column"] for fk in group} != set(target.primary_key):
                        continue
                    pairs = {frozenset(((left, fk["column"]), (right, fk["referenced_column"]))) for fk in group}
                    def edge(p):
                        if isinstance(p, exp.EQ) and isinstance(p.this, exp.Column) and isinstance(p.expression, exp.Column):
                            return frozenset(( (p.this.table.lower(), p.this.name.lower()),
                                               (p.expression.table.lower(), p.expression.name.lower()) ))
                        return None
                    if not pairs.issubset({edge(p) for p in predicates}):
                        continue
                    if not any(p is not None and edge(p) not in pairs
                               and any(c.table.lower() == right for c in p.find_all(exp.Column))
                               for p in predicates):
                        continue
                    # A mandatory WHERE comparison or explicit IS NOT NULL
                    # can make this nullable join a required match.
                    where = scope.expression.args.get("where")
                    required = False
                    for p in conjuncts(where.this) if where is not None else []:
                        if isinstance(p, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
                            required |= any(isinstance(c, exp.Column) and c.table.lower() == right
                                            and isinstance(v, exp.Literal)
                                            for c, v in ((p.this, p.expression), (p.expression, p.this)))
                        if isinstance(p, exp.Not) and isinstance(p.this, exp.Is) and isinstance(p.this.this, exp.Column) and isinstance(p.this.expression, exp.Null):
                            required |= p.this.this.table.lower() == right
                    if required:
                        continue
                    for measure in scope.expression.find_all(exp.Sum, exp.Avg):
                        if measure.find_ancestor(exp.Select) is not scope.expression:
                            continue
                        operand = measure.this
                        if isinstance(operand, exp.Column) and operand.table.lower() == left:
                            errors.append("filtered_left_join_measure_unproved")
    return list(dict.fromkeys(errors))
