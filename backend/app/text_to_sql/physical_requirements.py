"""Typed obligations for ordinary physical records, independent of entity IDs.

Conservative proofs over qualified SQL. No guessed business filters, no
permissions and no general SQL-equivalence claims. Unsupported forms must
be rewritten or independently reconciled; they are not silently approved.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from sqlglot import exp

from app.company.entity_rules import Identifier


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


class PhysicalGrouping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimensions: list[PhysicalDimension] = Field(min_length=1, max_length=20)


def check_physical_catalog(requirements, metadata):
    """The authorized catalog exposes exact table/column identifiers only."""
    for item in requirements.physical_aggregates:
        if item.table not in metadata or not set(item.columns).issubset(metadata[item.table]["columns"]):
            raise ValueError("Physical aggregate outside authorized schema")
    if requirements.physical_grouping:
        dims = [(d.table, d.column) for d in requirements.physical_grouping.dimensions]
        if len(set(dims)) != len(dims):
            raise ValueError("Duplicate physical grouping dimension")
        if any(t not in metadata or c not in metadata[t]["columns"] for t,c in dims):
            raise ValueError("Physical grouping outside authorized schema")


def _aggregate_proved(node, scope, obligation, catalog):
    from app.text_to_sql.requirements import physical, _nullable, _unique_per_entity, _count_operand
    sources = physical(scope)
    aliases = [a for a,t in sources.items() if t == obligation.table]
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
    if distinct != obligation.distinct:
        return False
    if distinct:
        columns = list(operand.expressions)
    elif isinstance(node, exp.Count):
        value, _, _ = _count_operand(node)
        columns = [value]
    else:
        columns = [operand]
    for alias in aliases:
        if not obligation.columns:
            if (not isinstance(columns[0], exp.Star) or _nullable(scope, alias)
                    or not _unique_per_entity(scope, alias, catalog)):
                continue
            return True
        if not all(isinstance(c, exp.Column) and c.table.lower() == alias for c in columns):
            continue
        if [c.name.lower() for c in columns] != [c.lower() for c in obligation.columns]:
            continue
        # COUNT/SUM/AVG may change under multiplication. MIN/MAX and
        # DISTINCT COUNT are insensitive to duplicates (not to missing rows).
        if not distinct and obligation.operation in ("count", "sum", "avg") and not _unique_per_entity(scope, alias, catalog):
            continue
        return True
    return False


def physical_errors(requirements, root, scopes, catalog):
    from app.text_to_sql.requirements import physical, _trace
    errors = []
    projections = root.expression.selects
    for item in requirements.physical_aggregates:
        if item.output_index >= len(projections):
            errors.append(f"physical_aggregate_unproved_{item.output_index + 1}")
            continue
        nodes = [(node, owner) for node, owner in _trace(projections[item.output_index], root, scopes)
                 if isinstance(node, (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max))]
        if not nodes or not all(_aggregate_proved(node, owner, item, catalog) for node,owner in nodes):
            errors.append(f"physical_aggregate_unproved_{item.output_index + 1}")
    if requirements.physical_grouping:
        # Prove the exact explicit grouping dimensions, not arbitrary
        # output-row uniqueness or grouping through a derived table.
        sources = physical(root)
        group = root.expression.args.get("group")
        actual = [(sources.get(c.table.lower()), c.name.lower()) for c in group.expressions
                  if isinstance(c, exp.Column)] if group is not None else []
        expected = [(d.table, d.column.lower()) for d in requirements.physical_grouping.dimensions]
        if group is None or len(actual) != len(group.expressions) or sorted(actual, key=str) != sorted(expected, key=str):
            errors.append("physical_grouping_unproved")
    return errors
