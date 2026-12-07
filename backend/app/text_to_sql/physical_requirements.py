"""Typed obligations for ordinary physical records, independent of entity IDs.

Conservative proofs over qualified SQL. No guessed business filters, no
permissions and no general SQL-equivalence claims. Unsupported forms must
be rewritten or independently reconciled; they are not silently approved.
"""
from __future__ import annotations

from typing import Literal
from decimal import Decimal, InvalidOperation
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictFloat, StrictStr, model_validator
from sqlglot import exp

from app.company.entity_rules import Identifier


class PhysicalPredicate(BaseModel):
    """Explicit literal condition on one named physical table/column."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    table: Identifier
    column: Identifier
    operator: Literal["eq","ne","gt","gte","lt","lte","is_null","not_null"]
    value: StrictInt | StrictFloat | StrictStr | None = None

    @model_validator(mode="after")
    def shape(self):
        if (self.operator in ("is_null","not_null")) != (self.value is None):
            raise ValueError("Null operators must have no literal; comparisons need one")
        return self


class PhysicalExistence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    root_table: Identifier
    related_table: Identifier
    negated: StrictBool

    @model_validator(mode="after")
    def shape(self):
        if self.root_table == self.related_table:
            raise ValueError("Self-related table roles are ambiguous")
        return self


class PhysicalAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: Identifier
    operation: Literal["count", "sum", "avg", "min", "max"]
    # [] means physical row count; otherwise the exact input column(s).
    columns: list[Identifier] = Field(default_factory=list, max_length=8)
    distinct: StrictBool = False
    output_index: int = Field(ge=0, le=99)

    @model_validator(mode="after")
    def shape(self):
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("Duplicate measure columns")
        if self.operation == "count":
            if self.distinct and not self.columns:
                raise ValueError("Distinct requires explicit column identity")
            if not self.distinct and len(self.columns) > 1:
                raise ValueError("Ordinary count accepts one column or rows")
        elif len(self.columns) != 1 or self.distinct:
            raise ValueError("Non-count measure needs one ordinary column")
        return self


class PhysicalDimension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: Identifier
    column: Identifier
    # Optional explicit projected dimension identifies its alias in a self-join.
    output_index: int | None = Field(default=None, ge=0, le=99)


class PhysicalGrouping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimensions: list[PhysicalDimension] = Field(min_length=1, max_length=20)


def check_physical_catalog(requirements, metadata):
    """The authorized catalog exposes exact table/column identifiers only."""
    for item in requirements.physical_aggregates:
        if item.table not in metadata or not set(item.columns).issubset(metadata[item.table]["columns"]):
            raise ValueError("Physical aggregate outside authorized schema")
    for item in requirements.physical_predicates:
        if item.table not in metadata or item.column not in metadata[item.table]["columns"]:
            raise ValueError("Physical predicate outside authorized schema")
    for item in requirements.physical_existence:
        if item.root_table not in metadata or item.related_table not in metadata:
            raise ValueError("Physical existence outside authorized schema")
    if requirements.physical_grouping:
        dims = [(d.table, d.column) for d in requirements.physical_grouping.dimensions]
        identities = [(d.table,d.column,d.output_index) for d in requirements.physical_grouping.dimensions]
        if len(set(identities)) != len(identities):
            raise ValueError("Duplicate physical grouping dimension")
        if any(t not in metadata or c not in metadata[t]["columns"] for t,c in dims):
            raise ValueError("Physical grouping outside authorized schema")


def _row_source(scope, alias, seen=None):
    """Trace a row-preserving direct projection chain; no arbitrary CTE proof."""
    from sqlglot.optimizer.scope import Scope
    seen=set() if seen is None else seen
    if (id(scope),alias) in seen:
        return None
    seen.add((id(scope),alias))
    source=scope.sources.get(alias)
    if isinstance(source,exp.Table):
        return source.name.lower()
    if not isinstance(source,Scope) or not isinstance(source.expression,exp.Select):
        return None
    query=source.expression
    if len(source.selected_sources)!=1 or any(query.args.get(k) for k in
            ("joins","group","having","distinct","limit","offset","qualify")):
        return None
    if not all(isinstance(x.this if isinstance(x,exp.Alias) else x,exp.Column) for x in query.selects):
        return None
    return _row_source(source,next(iter(source.selected_sources)),seen)


def _aggregate_proved(node, scope, obligation, catalog):
    from app.text_to_sql.requirements import physical, _nullable, _count_operand
    from app.text_to_sql.grain import at_most_one, projection_origin
    aliases = [a for a in scope.selected_sources if _row_source(scope,a)==obligation.table]
    if not aliases:
        return False
    # Exact simple operation only. Do not conflate an indicator SUM with an
    # arbitrary numerical sum, or COUNT(column) with COUNT(*) on nullable data.
    kind = {"count": exp.Count, "sum": exp.Sum, "avg": exp.Avg,
            "min": exp.Min, "max": exp.Max}[obligation.operation]
    if not isinstance(node, kind):
        return False
    operand = node.this
    distinct = isinstance(operand, exp.Distinct)
    if distinct != obligation.distinct and not (distinct and obligation.operation=="count" and not obligation.columns):
        return False
    if distinct:
        columns = list(operand.expressions)
    elif isinstance(node, exp.Count):
        value, _, conditions = _count_operand(node)
        if conditions:
            return False  # A filtered count is not a plain physical measure.
        columns = [value]
    else:
        columns = [operand]
    for alias in aliases:
        def origin(col):
            if not isinstance(col,exp.Column) or col.table.lower()!=alias:
                return None
            return projection_origin(col,scope)
        info=catalog.table(obligation.table)
        def nonnull(col):
            value=origin(col)
            return value is not None and value[0]==obligation.table and (
                value[1] in info.primary_key or any(c.name==value[1] and not c.nullable for c in info.columns))
        if not obligation.columns:
            if distinct:
                # DISTINCT on the complete nonnull identity counts physical
                # records, even after a multiplying join. Not an attribute count.
                identity={value[1] for c in columns if (value:=origin(c)) is not None}
                keys=[info.primary_key,*info.unique_keys]
                if all(nonnull(c) for c in columns) and any(key and set(key)==identity for key in keys):
                    return True
                continue
            col=columns[0]
            # COUNT(nonnull key) ignores a LEFT JOIN's synthetic NULL row;
            # COUNT(*) would instead count that row as one.
            if not (nonnull(col) or isinstance(col,exp.Star) and not _nullable(scope,alias)):
                continue
            if at_most_one(scope,alias,catalog):
                return True
            continue
        if [origin(c) for c in columns] != [(obligation.table,c.lower()) for c in obligation.columns]:
            continue
        # COUNT/SUM/AVG may change under multiplication. MIN/MAX and
        # DISTINCT COUNT are insensitive to duplicates (not to missing rows).
        if not distinct and obligation.operation in ("count", "sum", "avg") and not at_most_one(scope, alias, catalog):
            continue
        return True
    return False


def _literal_matches(node, value):
    if isinstance(value,str):
        return isinstance(node, exp.Literal) and node.is_string and node.this==value
    negative=isinstance(node,exp.Neg)
    if negative:
        node=node.this
    if not isinstance(node,exp.Literal) or node.is_string:
        return False
    try:
        return Decimal(("-" if negative else "")+str(node.this))==Decimal(str(value))
    except (InvalidOperation,ValueError):
        return False


def _matches_predicate(node, alias, item):
    def column(n):
        return isinstance(n,exp.Column) and n.table.lower()==alias and n.name.lower()==item.column
    if item.operator in ("is_null","not_null"):
        if item.operator=="not_null":
            if not isinstance(node,exp.Not):
                # SQL three-valued logic: a mandatory ordinary comparison
                # cannot be true with a NULL operand. No OR or null-safe equality.
                comparisons = (exp.EQ,exp.NEQ,exp.GT,exp.GTE,exp.LT,exp.LTE)
                return isinstance(node,comparisons) and (
                    column(node.this) or column(node.expression))
            node=node.this
        return isinstance(node,exp.Is) and column(node.this) and isinstance(node.expression,exp.Null)
    kinds={"eq":exp.EQ,"ne":exp.NEQ,"gt":exp.GT,"gte":exp.GTE,"lt":exp.LT,"lte":exp.LTE}
    inverse={"eq":"eq","ne":"ne","gt":"lt","gte":"lte","lt":"gt","lte":"gte"}
    return (isinstance(node,kinds[item.operator]) and column(node.this) and _literal_matches(node.expression,item.value)
            or isinstance(node,kinds[inverse[item.operator]]) and column(node.expression) and _literal_matches(node.this,item.value))


def _root_predicate(root,item):
    from app.text_to_sql.requirements import physical,_where
    # Root-scope mandatory WHERE only: never accept OR, nested filters,
    # or nullable ON predicates as proof of a root-wide condition.
    aliases=[a for a,t in physical(root).items() if t==item.table]
    return len(aliases)==1 and any(_matches_predicate(n,aliases[0],item) for n in _where(root))


def _related_existence(root,scopes,item,catalog):
    from app.text_to_sql.requirements import physical,_where,_on,_equal_keys,_nullable,_side
    from app.text_to_sql.correctness import key_pairs
    outer=physical(root)
    aliases=[a for a,t in outer.items() if t==item.root_table]
    if len(aliases)!=1 or _nullable(root,aliases[0]):
        return False
    anchor=aliases[0]
    joins=root.expression.args.get("joins") or []
    if anchor in {j.this.alias_or_name.lower() for j in joins}:
        return False
    pairs=key_pairs(catalog,item.root_table,item.related_table)
    def exact_relationship(conditions,a):
        # A restricted child population cannot prove plain existence or
        # absence of *all* related records. Independent review can repair
        # a mis-extracted advisory obligation, but proof never guesses.
        return any(group and len(conditions)==len(group) and
                   all(_equal_keys(conditions,anchor,x,a,y) for x,y in group) for group in pairs)
    if not item.negated:
        for join in joins:
            a=join.this.alias_or_name.lower()
            if outer.get(a)!=item.related_table or _side(join) not in ("","INNER") or str(join.args.get("kind") or "").upper() not in ("","INNER"):
                continue
            if exact_relationship(_on(join),a):
                return True
    for pred in _where(root):
        negated=isinstance(pred,exp.Not)
        node=pred.this if negated else pred
        if negated!=item.negated or not isinstance(node,exp.Exists):
            continue
        query=node.this
        if isinstance(query,exp.Subquery):
            query=query.this
        inner=scopes.get(id(query))
        if inner is None or query.args.get("joins") or any(query.args.get(k) is not None for k in ("group","having","limit","offset")):
            continue
        if any(query.find_all(exp.AggFunc)):
            continue
        local=physical(inner)
        if len(local)!=1 or len(inner.selected_sources)!=1 or anchor in inner.selected_sources:
            continue
        a,t=next(iter(local.items()))
        if t!=item.related_table:
            continue
        if exact_relationship(_where(inner),a):
            return True
    return False


def physical_errors(requirements, root, scopes, catalog):
    from app.text_to_sql.requirements import physical, _projection_expression
    from app.text_to_sql.grain import projection_origin
    errors = []
    projections = root.expression.selects
    for i,item in enumerate(requirements.physical_predicates):
        if not _root_predicate(root,item):
            errors.append(f"physical_predicate_unproved_{i+1}")
    for i,item in enumerate(requirements.physical_existence):
        if not _related_existence(root,scopes,item,catalog):
            errors.append(f"physical_existence_unproved_{i+1}")
    for item in requirements.physical_aggregates:
        if item.output_index >= len(projections):
            errors.append(f"physical_aggregate_unproved_{item.output_index + 1}")
            continue
        node, owner = _projection_expression(projections[item.output_index], root, scopes)
        if not _aggregate_proved(node, owner, item, catalog):
            errors.append(f"physical_aggregate_unproved_{item.output_index + 1}")
    if requirements.physical_grouping:
        # Prove the exact explicit grouping dimensions, not arbitrary
        # output-row uniqueness or grouping through a derived table.
        from sqlglot.optimizer.scope import Scope
        owner=root
        seen=set()
        while owner.expression.args.get("group") is None and id(owner) not in seen:
            seen.add(id(owner))
            query=owner.expression
            if len(owner.selected_sources)!=1 or any(query.args.get(k) for k in
                    ("joins","distinct","having","limit","offset","qualify")):
                break
            if not all(isinstance(x.this if isinstance(x,exp.Alias) else x,exp.Column) for x in query.selects):
                break
            _,source=next(iter(owner.selected_sources.values()))
            if not isinstance(source,Scope) or not isinstance(source.expression,exp.Select):
                break
            owner=source
        group = owner.expression.args.get("group")
        actual = [projection_origin(c, owner) for c in group.expressions
                  if isinstance(c, exp.Column)] if group is not None else []
        expected = [(d.table, d.column.lower()) for d in requirements.physical_grouping.dimensions]
        valid = (group is not None and not any(v for k,v in group.args.items() if k!="expressions")
                 and len(actual) == len(group.expressions) and sorted(actual, key=str) == sorted(expected, key=str))
        if valid:
            # When a dimension explicitly identifies its projected position,
            # check the actual qualified column, not just its physical origin.
            # Reject ambiguity for repeated physical tables without a role.
            used=set()
            for dim in requirements.physical_grouping.dimensions:
                options=[i for i,c in enumerate(group.expressions)
                         if i not in used and projection_origin(c,owner)==(dim.table,dim.column.lower())]
                if dim.output_index is not None:
                    if owner is not root or dim.output_index>=len(projections):
                        valid=False
                        break
                    node=projections[dim.output_index]
                    node=node.this if isinstance(node,exp.Alias) else node
                    options=[i for i in options if isinstance(node,exp.Column)
                             and node.table.lower()==group.expressions[i].table.lower()
                             and node.name.lower()==group.expressions[i].name.lower()]
                elif sum(1 for table in physical(owner).values() if table==dim.table)>1:
                    valid=False
                    break
                if len(options)!=1:
                    valid=False
                    break
                used.add(options[0])
        if not valid:
            errors.append("physical_grouping_unproved")
    return errors
