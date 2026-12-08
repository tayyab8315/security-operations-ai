"""Progressive schema-selection hints, not authorization or intent interpretation."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from app.company.entity_rules import get_entity_rules
from app.schema_catalog.relationships import relationship_groups, expand_paths
from app.schema_catalog.retrieval import rank_metadata
from app.semantic_layer.metrics import METRICS
from app.text_to_sql.retry_policy import required_physical_tables


@dataclass(frozen=True)
class SelectionScope:
    metadata: dict
    ranked: tuple[str, ...]
    full_names: tuple[str, ...]


def contract_table_hints(requirements):
    """Collect typed physical, entity and metric references as retrieval hints.

    Entity roots are not mandatory SQL tables: a proven foreign-key count
    may satisfy an entity obligation without a redundant root join.
    """
    if requirements is None:
        return set()
    names = required_physical_tables(requirements)
    entities = {item.entity_id for item in
                [*requirements.entity_counts, *requirements.entity_existence]}
    if requirements.entity_population:
        entities.add(requirements.entity_population)
    rules = get_entity_rules()
    for entity in entities:
        rule = rules[entity]
        names.add(rule.table)
        if rule.related:
            names.add(rule.related.table)
    if requirements.simple_metric:
        names.update(METRICS[requirements.simple_metric]["required_tables"])
    return names


def selection_scope(question, metadata, catalog, requirements, *, top_k, rank=None):
    """Return a smaller authorized detail view, or None for full selection.

    Ranking failure, missing contract references, no meaningful reduction
    or an incomplete rank are reasons to retain the full view. Expand
    unique bridge paths using the FULL permission-filtered FK graph.
    """
    if requirements is None or len(metadata) <= top_k:
        return None
    try:
        ranked = list((rank or rank_metadata)(question, metadata))
        if len(ranked) != len(metadata) or set(ranked) != set(metadata):
            return None
        required = contract_table_hints(requirements)
        if not required.issubset(metadata):
            return None
        seeds = list(dict.fromkeys([*ranked[:top_k], *sorted(required)]))
        groups = relationship_groups(catalog, metadata)
        included = set(expand_paths(seeds, groups))
        if not included or not included.issubset(metadata) or included == set(metadata):
            return None
        scoped = {name: deepcopy(metadata[name]) for name in sorted(included)}
        # Keep only complete relationship groups whose endpoints are in the
        # detail view; the full graph remains authoritative for selection.
        for name, item in scoped.items():
            if "relationships" in item or "foreign_key_groups" in item:
                item["relationships"] = [
                    f"{a} -> {right}.{b}" for left, right, pairs in groups
                    if left == name and right in included for a, b in pairs]
                item["foreign_key_groups"] = [
                    {"target": right, "pairs": list(pairs)}
                    for left, right, pairs in groups if left == name and right in included]
        return SelectionScope(scoped, tuple(name for name in ranked if name in included),
                              tuple(sorted(metadata)))
    except Exception:
        # Optional retrieval must not block ordinary authorized selection.
        return None
