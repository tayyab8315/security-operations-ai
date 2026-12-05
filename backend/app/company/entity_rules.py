"""Approved business entities: typed metadata, never executable SQL.

Supported shape: a single primary key, equality filters, explicitly
unrestricted columns, and optionally one declared child FK relationship.
"""
from __future__ import annotations
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictFloat, StrictStr, model_validator

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")]
Scalar = StrictInt | StrictFloat | StrictStr


class RelatedRule(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    table: Identifier
    foreign_key: Identifier
    filters: dict[Identifier, Scalar] = Field(default_factory=dict)


class EntityRule(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    description: str
    table: Identifier
    key: Identifier
    filters: dict[Identifier, Scalar] = Field(default_factory=dict)
    unrestricted_columns: list[Identifier] = Field(default_factory=list)
    related: RelatedRule | None = None

    @model_validator(mode="after")
    def coherent(self):
        if set(self.filters) & set(self.unrestricted_columns):
            raise ValueError("Entity cannot require and forbid filtering the same column")
        if self.related and self.related.table == self.table:
            raise ValueError("Self-relationship is unsupported")
        return self


def foreign_keys_to(catalog, table, rule):
    info = catalog.table(table)
    if not info:
        return set()
    groups = info.foreign_key_groups or [[fk] for fk in info.foreign_keys]
    return {group[0]["column"] for group in groups if len(group) == 1
            and group[0]["referenced_table"] == rule.table
            and group[0]["referenced_column"] == rule.key}


def check_rule_catalog(rule, catalog):
    table = catalog.table(rule.table)
    if table is None or list(table.primary_key) != [rule.key]:
        raise ValueError("Entity requires its declared single primary key")
    if not all(table.has_column(c) for c in [*rule.filters, *rule.unrestricted_columns]):
        raise ValueError("Unknown entity column")
    if rule.related:
        child = catalog.table(rule.related.table)
        if (child is None or not all(child.has_column(c) for c in rule.related.filters)
                or rule.related.foreign_key not in foreign_keys_to(catalog, rule.related.table, rule)):
            raise ValueError("Related rule requires a declared complete foreign key")


def get_entity_rules():
    from app.company.registry import get_company_profile
    return get_company_profile().entity_rules


def legacy_entity(kind, employment, deployed=False):
    from app.company.registry import get_company_profile
    name = get_company_profile().legacy_person_entities.get(kind + ":" + ("deployed" if deployed else employment))
    if name is None:
        raise ValueError("Unknown compatibility entity")
    return name


def rule_payload(rules=None):
    rules = get_entity_rules() if rules is None else rules
    return {name: rule.model_dump() for name, rule in rules.items()}
