"""Semantic schema selection from reviewed, authorized metadata.

No hand-written user-word-to-table mappings. No raw rows enter selection.
The model proposes table names; Python enforces the authorized set and
expands declared FK paths. Model output is advisory, never authorization.
"""
from __future__ import annotations
import json
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.semantic_layer.definitions import get_definitions, get_status_vocabularies
from app.company.registry import get_company_profile
from app.company.entity_rules import rule_payload
from app.semantic_layer.metrics import MetricId, get_metrics, confirmed_metric
from app.text_to_sql.linking import LinkedSchema
from app.schema_catalog.relationships import relationship_groups, expand_paths
from app.text_to_sql.symbolic import QueryContract, CONTRACT_INSTRUCTIONS
from app.llm.prompt_registry import compose_prompt

class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tables: list[str]
    needs_clarification: bool = False
    clarification: str | None = None
    simple_metric: MetricId | None = None
    query_contract: dict | None = None
    explicit_projection_count: int | None = Field(default=None, ge=1, le=100)

    @field_validator("simple_metric", mode="before")
    @classmethod
    def registered_metric_only(cls, value):
        return confirmed_metric(value)

    @field_validator("tables", mode="before")
    @classmethod
    def optional_tables(cls, value):
        return [] if value is None else value

def definitions_for_schema(catalog, tables):
    """Select definitions by schema references, not user wording."""
    names = set(tables)
    known = set(catalog.tables)
    result = []
    for definition in get_definitions():
        refs = set(re.findall(r"\b([a-zA-Z_][a-zA-Z_0-9]*)\.[a-zA-Z_][a-zA-Z_0-9]*",
                              definition["definition"] + " " + definition["sql_hint"])) & known
        if refs.issubset(names):
            result.append(definition)
    return result

def catalog_input(catalog, role):
    allowed = sorted(t for t in catalog.tables if catalog.role_can_access_table(role, t))
    view = catalog.filtered_schema(role, allowed)
    result = {t: {"columns": [c["name"] for c in spec["columns"]],
                "primary_key": spec["primary_key"] if spec["primary_key"] == catalog.table(t).primary_key else [],
                "relationships": [f'{fk["column"]} -> {fk["referenced_table"]}.{fk["referenced_column"]}'
                                  for fk in spec["foreign_keys"]]}
            for t, spec in view.items()}
    groups = relationship_groups(catalog, result)
    for table, item in result.items():
        item["relationships"] = [f"{a} -> {right}.{b}" for left, right, pairs in groups if left == table for a,b in pairs]
        item["foreign_key_groups"] = [{"target": right, "pairs": list(pairs)} for left,right,pairs in groups if left == table]
    from app.semantic_layer.table_registry import runtime_meanings
    for table, meaning in runtime_meanings(catalog, role).items():
        if table in result and set(meaning["column_meanings"]).issubset(result[table]["columns"]):
            result[table]["reviewed_description"] = meaning
    return result

def compact_catalog(metadata):
    """Lossless identifiers and FK groups; no ranking-based authorization pruning."""
    result = {}
    for name, item in metadata.items():
        row = {"columns": item["columns"]}
        if item.get("primary_key"):
            row["primary_key"] = item["primary_key"]
        if item.get("foreign_key_groups"):
            row["foreign_key_groups"] = item["foreign_key_groups"]
        elif item.get("relationships"):
            row["relationships"] = item["relationships"]
        if item.get("reviewed_description"):
            row["reviewed_description"] = item["reviewed_description"]
        result[name] = row
    return result


def selection_system():
    """Resolve reviewed company rules at request time."""
    return compose_prompt("database.schema_selection",
                          company_rules=get_company_profile().prompt_rules.schema_selection)


# Compatibility snapshot; runtime calls selection_system.
SYSTEM = selection_system()
def selection_messages(question, metadata, definitions, correction=None, *, original_question=None,
                       data_intent=None, previous_questions=None, response_language="English", previous_clarification=None, conversation_context=None, symbolic_enabled=False, requirements=None, ranked_tables=None, full_catalog_names=None):
    from app.schema_catalog.retrieval import rank_for_selection
    ranked = rank_for_selection(question, metadata) if ranked_tables is None else list(ranked_tables)
    system = selection_system()
    if full_catalog_names is not None:
        system += compose_prompt("database.progressive_selection")
    if symbolic_enabled:
        system += "\n" + CONTRACT_INSTRUCTIONS + "\nQueryContract JSON schema: " + json.dumps(QueryContract.model_json_schema(), ensure_ascii=False)
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"question": question, "authorized_catalog": compact_catalog(metadata), "advisory_ranked_tables": ranked,
                 "business_definitions": definitions, "previous_validation_error": correction,
                 "company_context": get_company_profile().public_context(),
                 "approved_entities": rule_payload(),
                 "status_vocabularies": {k:v for k,v in get_status_vocabularies().items() if k.split(".")[0] in metadata and k.split(".")[1] in metadata[k.split(".")[0]]["columns"]},
                 "original_question": original_question or question, "advisory_intent": data_intent or {},
                 "previous_user_questions": previous_questions or [], "previous_clarification": previous_clarification,
                 "conversation_context":conversation_context or {},
                 "response_language": response_language, "confirmed_metrics": get_metrics(),
                 "independent_requirements": requirements,
                 **({"full_authorized_table_names": list(full_catalog_names)} if full_catalog_names is not None else {})}, ensure_ascii=False, separators=(",", ":"))}]

def resolve_selection(selection, catalog, allowed):
    metadata = allowed if isinstance(allowed, dict) else {name: {"columns": catalog.table(name).column_names()} for name in allowed if catalog.table(name)}
    allowed = set(metadata)
    seeds = list(dict.fromkeys(selection.tables))
    if not seeds or len(selection.tables) > len(allowed) or not set(seeds).issubset(allowed):
        raise ValueError("Schema selection contains missing or unauthorized tables")
    if selection.simple_metric:
        required = set(get_metrics()[selection.simple_metric]["required_tables"])
        if set(seeds) != required:
            raise ValueError("Unrestricted scalar metric requires exactly its confirmed tables")
    groups = relationship_groups(catalog, metadata)
    expanded = seeds if selection.simple_metric else expand_paths(seeds, groups)
    return LinkedSchema(tables=expanded, join_paths=[
        (left, a, right, b) for left,right,pairs in groups
        if left in expanded and right in expanded for a,b in pairs])
