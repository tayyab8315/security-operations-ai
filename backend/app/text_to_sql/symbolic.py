"""Restricted, compositional query contracts and deterministic SQL compilation.

No question matching, arbitrary SQL fragments or model-selected join predicates.
All identifiers resolve against an authorized catalog. Each related aggregate
uses its own correlated subquery to preserve the root grain. Unsupported
operations belong to the existing dynamic generator, not a guessed rewrite.
The contract remains model-derived; an independent semantic review is mandatory
before executing compiled SQL.
"""
from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from app.semantic_layer.definitions import get_synthetic_status_columns, get_status_vocabularies
from app.company.registry import get_company_profile
from app.company.entity_rules import get_entity_rules, legacy_entity, check_rule_catalog
from app.text_to_sql.plan import PlanAndSQL, QueryPlan

Scalar = StrictInt | StrictFloat | StrictStr
Operator = Literal["eq", "ne", "lt", "le", "gt", "ge", "in", "not_in", "is_null", "not_null"]
Aggregate = Literal["count", "sum", "avg", "min", "max"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Person(StrictModel):
    kind: Literal["guard", "employee"]
    employment: Literal["any", "employed", "former"] = "any"


class Column(StrictModel):
    step: int = Field(default=0, ge=0, le=6)
    name: str


class Predicate(StrictModel):
    column: Column
    operator: Operator
    value: Scalar | list[Scalar] | None = None


class Step(StrictModel):
    table: str
    # Which table owns the declared FK? Select the complete FK column group.
    foreign_key_side: Literal["previous", "next"]
    foreign_key_columns: list[str] = Field(default_factory=list, max_length=8)
    person: Person | None = None
    entity_id: str | None = None


class Relation(StrictModel):
    steps: list[Step] = Field(min_length=1, max_length=6)
    filters: list[Predicate] = Field(default_factory=list, max_length=24)


class Existence(StrictModel):
    relation: Relation
    negated: StrictBool = False


class Output(StrictModel):
    alias: str
    operation: Literal["column", "count", "sum", "avg", "min", "max"]
    column: Column | None = None
    relation: Relation | None = None
    distinct: StrictBool = False
    zero_if_empty: StrictBool = False
    round_digits: int | None = Field(default=None, ge=0, le=6)


class QueryContract(StrictModel):
    root: str
    person: Person | None = None
    entity_id: str | None = None
    mode: Literal["root_rows", "root_aggregate", "root_grouped"]
    group_by: list[Column] = Field(default_factory=list, max_length=20)
    filters: list[Predicate] = Field(default_factory=list, max_length=24)
    existence: list[Existence] = Field(default_factory=list, max_length=12)
    outputs: list[Output] = Field(min_length=1, max_length=20)


class UnsupportedContract(ValueError):
    pass


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", value):
        raise UnsupportedContract("Invalid SQL identifier")
    return value


def literal(value):
    if isinstance(value, bool) or value is None:
        raise UnsupportedContract("Use explicit null predicates")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise UnsupportedContract("Invalid numeric literal")
        return str(value)
    if isinstance(value, str) and len(value) <= 500 and not any(ord(ch) < 32 or ch == "\\" for ch in value):
        # SQL-standard doubled quotes work with or without MariaDB's
        # NO_BACKSLASH_ESCAPES mode. Backslashes and control characters
        # were rejected above; no untrusted SQL fragments are accepted.
        return "'" + value.replace("'", "''") + "'"
    raise UnsupportedContract("Unsupported literal")


class Compiler:
    def __init__(self, catalog, view, *, entity_rules=None):
        self.catalog = catalog
        self.view = view
        self.entity_rules = get_entity_rules() if entity_rules is None else entity_rules
        self.tables = set()

    def table(self, name):
        identifier(name)
        if name not in self.view or not self.catalog.table(name):
            raise UnsupportedContract("Table outside selected authorized schema")
        self.tables.add(name)
        return name

    def column(self, names, aliases, column):
        if column.step >= len(names):
            raise UnsupportedContract("Column step outside path")
        name = identifier(column.name)
        table = names[column.step]
        if name not in {c["name"] for c in self.view[table]["columns"]}:
            raise UnsupportedContract("Column outside selected authorized schema")
        if table + "." + name in get_synthetic_status_columns():
            raise UnsupportedContract("Synthetic status has no confirmed meaning")
        return aliases[column.step] + "." + name

    def entity_filters(self, names, aliases, index, entity_id, person=None):
        if person is not None:
            legacy = legacy_entity(person.kind, person.employment)
            if entity_id is not None and entity_id != legacy:
                raise UnsupportedContract("Conflicting entity selections")
            entity_id = legacy
        if entity_id is None:
            return []
        rule = self.entity_rules.get(entity_id)
        if rule is None or names[index] != rule.table:
            raise UnsupportedContract("Entity does not match the selected table")
        check_rule_catalog(rule, self.catalog)
        result = [self.column(names, aliases, Column(step=index, name=col)) + " = " + literal(value)
                  for col, value in rule.filters.items()]
        if rule.related:
            # Do not guess the relevant child scope. The model must use a
            # base entity and explicit related path for grouped measures,
            # or use the dynamic generator and independent obligation.
            raise UnsupportedContract("Related entity requires explicit path or dynamic SQL")
        return result

    def predicate(self, names, aliases, predicate, *, related=False):
        col = predicate.column
        if related and col.step == 0:
            raise UnsupportedContract("Relation filters must constrain related rows, not root")
        ref = self.column(names, aliases, col)
        op, value = predicate.operator, predicate.value
        if op in ("is_null", "not_null"):
            if value is not None:
                raise UnsupportedContract("NULL operators take no value")
            return ref + (" IS NULL" if op == "is_null" else " IS NOT NULL")
        if op in ("in", "not_in"):
            if not isinstance(value, list) or not value or len(value) > 40:
                raise UnsupportedContract("IN requires a bounded nonempty value list")
            vals = value
        else:
            if value is None or isinstance(value, list):
                raise UnsupportedContract("Comparison requires one scalar")
            vals = [value]
        vocabulary = get_status_vocabularies().get(names[col.step] + "." + col.name)
        # Observed inferred values are not exhaustive; only confirmed
        # mappings constrain values deterministically.
        if vocabulary and vocabulary["provenance"] == "CONFIRMED" and any(v not in vocabulary["values"] for v in vals):
            raise UnsupportedContract("Value outside confirmed vocabulary")
        if op in ("in", "not_in"):
            return ref + (" IN (" if op == "in" else " NOT IN (") + ", ".join(literal(v) for v in vals) + ")"
        operators = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
        return ref + " " + operators[op] + " " + literal(value)

    def relationship(self, names, aliases, index, step):
        left, right = names[index-1:index+1]
        owner, target = (left, right) if step.foreign_key_side == "previous" else (right, left)
        info = self.catalog.table(owner)
        groups = info.foreign_key_groups or [[fk] for fk in info.foreign_keys]
        candidates = [group for group in groups if all(fk["referenced_table"] == target for fk in group)]
        if step.foreign_key_columns:
            requested = set(step.foreign_key_columns)
            candidates = [group for group in candidates if {fk["column"] for fk in group} == requested]
        if len(candidates) != 1:
            raise UnsupportedContract("Ambiguous or undeclared relationship")
        pairs = []
        source_idx, dest_idx = (index-1, index) if step.foreign_key_side == "previous" else (index, index-1)
        for fk in candidates[0]:
            a = self.column(names, aliases, Column(step=source_idx, name=fk["column"]))
            b = self.column(names, aliases, Column(step=dest_idx, name=fk["referenced_column"]))
            pairs.append(a + " = " + b)
        return " AND ".join(pairs)

    def relation(self, root, relation):
        names = [root] + [self.table(step.table) for step in relation.steps]
        if len(set(names)) != len(names):
            raise UnsupportedContract("Repeated physical table paths require dynamic SQL")
        aliases = ["r"] + [f"p{i}" for i in range(1, len(names))]
        conditions = []
        sources = ""
        for i, step in enumerate(relation.steps, 1):
            on = self.relationship(names, aliases, i, step)
            if i == 1:
                sources = f" FROM {names[i]} {aliases[i]}"
                conditions.append(on)
            else:
                sources += f" JOIN {names[i]} {aliases[i]} ON {on}"
            conditions.extend(self.entity_filters(names, aliases, i, step.entity_id, step.person))
        conditions.extend(self.predicate(names, aliases, pred, related=True) for pred in relation.filters)
        return names, aliases, sources + " WHERE " + " AND ".join(conditions)

    def aggregate(self, names, aliases, output):
        op = output.operation
        if op not in ("count", "sum", "avg", "min", "max"):
            raise UnsupportedContract("Expected aggregate operation")
        if output.column is None:
            if op != "count" or output.distinct:
                raise UnsupportedContract("Aggregate requires a column")
            value = "*"
        else:
            value = self.column(names, aliases, output.column)
        if output.distinct and op != "count":
            raise UnsupportedContract("Only COUNT supports DISTINCT in this contract")
        return op.upper() + "(" + ("DISTINCT " if output.distinct else "") + value + ")"

    def output(self, contract, output):
        alias = identifier(output.alias)
        if output.operation == "column":
            if contract.mode not in ("root_rows", "root_grouped") or output.column is None or output.relation is not None or output.distinct or output.zero_if_empty or output.round_digits is not None:
                raise UnsupportedContract("Invalid root projection")
            expr = self.column([contract.root], ["r"], output.column)
        elif output.relation is not None:
            if contract.mode != "root_rows":
                raise UnsupportedContract("Related scalar aggregate requires root-row mode")
            names, aliases, tail = self.relation(contract.root, output.relation)
            if output.column is not None and output.column.step == 0:
                raise UnsupportedContract("Do not aggregate root values over related rows")
            # A numeric measure must be reached through child edges, followed
            # only by parent lookups. Otherwise duplication cannot be excluded.
            if output.operation in ("sum", "avg"):
                if output.column is None:
                    raise UnsupportedContract("Numeric measure needs a column")
                at = output.column.step
                if any(s.foreign_key_side != "next" for s in output.relation.steps[:at]) or any(
                    s.foreign_key_side != "previous" for s in output.relation.steps[at:]
                ):
                    raise UnsupportedContract("Potential measure fan-out; use dynamic preaggregation")
            if output.operation == "count" and not output.distinct:
                # A COUNT of an earlier key can also multiply across child joins.
                at = output.column.step if output.column is not None else len(output.relation.steps)
                if any(s.foreign_key_side != "next" for s in output.relation.steps[:at]) or any(
                    s.foreign_key_side != "previous" for s in output.relation.steps[at:]
                ):
                    raise UnsupportedContract("Potential count fan-out; use distinct entity key")
            expr = "(SELECT " + self.aggregate(names, aliases, output) + tail + ")"
        else:
            if contract.mode not in ("root_aggregate", "root_grouped"):
                raise UnsupportedContract("Root aggregate mixed with root projections")
            expr = self.aggregate([contract.root], ["r"], output)
        if output.round_digits is not None:
            expr = f"ROUND({expr}, {output.round_digits})"
        if output.zero_if_empty:
            expr = f"COALESCE({expr}, 0)"
        return expr + " AS " + alias

    def compile(self, contract):
        root = self.table(contract.root)
        aliases = [o.alias.casefold() for o in contract.outputs]
        if len(aliases) != len(set(aliases)):
            raise UnsupportedContract("Duplicate output aliases")
        conditions = self.entity_filters([root], ["r"], 0, contract.entity_id, contract.person)
        conditions.extend(self.predicate([root], ["r"], pred) for pred in contract.filters)
        for exists in contract.existence:
            _, _, tail = self.relation(root, exists.relation)
            conditions.append(("NOT EXISTS" if exists.negated else "EXISTS") + " (SELECT 1" + tail + ")")
        group_refs = []
        if contract.mode == "root_grouped":
            if not contract.group_by or not any(o.operation != "column" for o in contract.outputs):
                raise UnsupportedContract("Grouped aggregate needs dimensions and measures")
            group_refs = [self.column([root], ["r"], c) for c in contract.group_by]
            if len(set(group_refs)) != len(group_refs):
                raise UnsupportedContract("Duplicate grouping dimensions")
            dimensions = [self.column([root], ["r"], o.column) for o in contract.outputs
                          if o.operation == "column" and o.column is not None]
            if not set(dimensions).issubset(group_refs):
                raise UnsupportedContract("Every projected dimension must be grouped")
        elif contract.group_by:
            raise UnsupportedContract("Grouping requires root_grouped mode")
        outputs = [self.output(contract, o) for o in contract.outputs]
        sql = "SELECT " + ", ".join(outputs) + " FROM " + root + " r"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        if group_refs:
            sql += " GROUP BY " + ", ".join(group_refs)
        plan = QueryPlan(intent="list" if contract.mode == "root_rows" else "aggregate",
                         tables=sorted(self.tables), expected_columns=[o.alias for o in contract.outputs])
        return PlanAndSQL(plan=plan, sql=sql)


def compile_contract(contract, catalog, view, *, entity_rules=None):
    return Compiler(catalog, view, entity_rules=entity_rules).compile(QueryContract.model_validate(contract))


def compile_confirmed_metric(metric, catalog, view, *, entity_rules=None, metric_entities=None):
    """Compile an unrestricted scalar count of a registered entity."""
    rules = get_entity_rules() if entity_rules is None else entity_rules
    mapping = get_company_profile().metric_entities if metric_entities is None else metric_entities
    if metric not in mapping or mapping[metric] not in rules:
        raise UnsupportedContract("Unregistered count metric")
    rule = rules[mapping[metric]]
    check_rule_catalog(rule, catalog)
    compiler = Compiler(catalog, view, entity_rules=rules)
    root = compiler.table(rule.table)
    names, aliases = [root], ["u"]
    conditions = [compiler.column(names, aliases, Column(name=col)) + " = " + literal(value)
                  for col, value in rule.filters.items()]
    projection, source = "COUNT(*)", root + " u"
    if rule.related:
        child = compiler.table(rule.related.table)
        names, aliases = [root, child], ["u", "sa"]
        on = compiler.relationship(names, aliases, 1, Step(table=child, foreign_key_side="next",
                                   foreign_key_columns=[rule.related.foreign_key]))
        source += " JOIN " + child + " sa ON " + on
        conditions.extend(compiler.column(names, aliases, Column(step=1, name=col)) + " = " + literal(value)
                          for col, value in rule.related.filters.items())
        projection = "COUNT(DISTINCT " + compiler.column(names, aliases, Column(name=rule.key)) + ")"
    alias = identifier(metric)
    sql = f"SELECT {projection} AS {alias} FROM {source}"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    return PlanAndSQL(plan=QueryPlan(intent="count", tables=sorted(compiler.tables), expected_columns=[alias]), sql=sql)


CONTRACT_INSTRUCTIONS = (
    "For queries fully expressible in the restricted QueryContract schema, include query_contract. "
    "It is a formal description, NOT SQL. Use root_rows for one row per root entity (including independent "
    "related aggregates and existence or absence tests). Use root_aggregate for scalar aggregates of root rows. "
    "Use root_grouped with group_by for root-column dimensions and root aggregates; every projected dimension must be grouped. "
    "A column step of 0 refers to root; steps 1..N refer to successive related tables. "
    "Every relationship step names its exact table and the side owning the declared foreign key "
    "(previous or next), and all FK columns if ambiguous. Relation filters constrain related rows only. "
    "Set entity_id to an approved entity only when its definition exactly matches the request. "
    "Ordinary physical-table records need no entity ID: use null and explicit authorized columns and predicates. "
    "For entities requiring related records, use the base entity and explicit approved related path and filters, "
    "or fall back to dynamic SQL when the relationship cannot be represented. Preserve zero related counts via correlated aggregation. "
    "Include exactly the requested output fields in requested order. Never add a filter or join "
    "not required by the question or approved business definition. If ANY requested operation cannot be "
    "expressed (e.g. group by non-root attributes, ranking, arithmetic across metrics, OR, complex comparisons, "
    "window functions, ordering, limit, percentages, ratios, arithmetic or ambiguous joins), set query_contract=null rather than omit it. "
    "A COUNT of an approved entity must use its eligible key and required filters, not an unrelated event key. "
    "Do not approximate a percentage with an average or ratio. "
    "For a known unrestricted simple_metric, query_contract may be null. "
)
