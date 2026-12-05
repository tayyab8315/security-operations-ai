"""Conservative metadata-driven row scope. Trusted identity only.

An explicit mandatory WHERE equality is required for every restricted
physical alias. Nested queries, CTEs and unions remain unsupported for
restricted records. This is authorization, not business semantic inference.
"""
from __future__ import annotations
from sqlglot import exp, parse

def mandatory_conjuncts(node):
    if isinstance(node, exp.Paren):
        return mandatory_conjuncts(node.this)
    if isinstance(node, exp.And):
        return mandatory_conjuncts(node.this) + mandatory_conjuncts(node.expression)
    return [node]


def scope_columns(profile, role):
    role = getattr(role, "value", role)
    result = {}
    if profile.row_scope is not None and profile.row_scope.role == role:
        result.update({table: profile.row_scope.column for table in profile.row_scope.tables})
    for table, column in profile.row_policies.get(role, {}).items():
        if table in result and result[table] != column:
            raise ValueError("Conflicting row policy")
        result[table] = column
    return result


def row_scope_ok(sql, identity, tables, policies):
    required = set(tables) & set(policies)
    if not required:
        return True
    if type(identity) is not int:
        return False
    try:
        statements = [s for s in parse(sql, read="mysql") if s is not None]
        if len(statements) != 1:
            return False
        tree = statements[0]
        if not isinstance(tree, exp.Select) or tree.args.get("with") or tree.args.get("with_"):
            return False
        if len(list(tree.find_all(exp.Select))) != 1 or any(tree.find_all(exp.Subquery)) or any(tree.find_all(exp.Union)):
            return False
        sources = list(tree.find_all(exp.Table))
        if any(t.db or t.catalog for t in sources):
            return False
        aliases = {t.alias_or_name.lower(): t.name.lower() for t in sources}
        if len(aliases) != len(sources) or not required.issubset(aliases.values()):
            return False
        own = {a: policies[t] for a,t in aliases.items() if t in policies}
        where = tree.args.get("where")
        if not own or where is None:
            return False
        restricted = set()
        for predicate in mandatory_conjuncts(where.this):
            if not isinstance(predicate, exp.EQ):
                continue
            for col, val in ((predicate.this, predicate.expression),(predicate.expression,predicate.this)):
                if not isinstance(col, exp.Column) or not isinstance(val, exp.Literal) or val.is_string:
                    continue
                if val.name != str(identity):
                    continue
                alias = col.table.lower() if col.table else next(iter(aliases)) if len(aliases) == 1 else ""
                if alias in own and col.name.lower() == own[alias]:
                    restricted.add(alias)
        return set(own) == restricted
    except Exception:
        return False
