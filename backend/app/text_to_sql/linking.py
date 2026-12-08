"""Dynamic schema linking (spec §5.3).

Deterministic keyword/synonym scoring over the schema catalog selects the
relevant tables for a question; FK-graph expansion then adds the join
paths (intermediate tables) needed to connect them. Only the linked,
permission-filtered schema is ever sent to the LLM — never the full
101-table schema.
"""
from __future__ import annotations

import re
import math
from functools import lru_cache
from collections import deque
from dataclasses import dataclass, field

from app.schema_catalog.service import Catalog, load_catalog
from app.database.models import Role
from app.core.config import get_settings
from app.semantic_layer.definitions import get_term_table_synonyms

_TOKEN = re.compile(r"[^\W]+", re.UNICODE)
MAX_TABLES = 16
INITIAL_TABLES = 6


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@dataclass
class LinkedSchema:
    tables: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    join_paths: list[tuple[str, str, str, str]] = field(default_factory=list)


def _score_tables(question: str, catalog: Catalog) -> dict[str, float]:
    tokens = tokenize(question)
    token_set = set(tokens)
    scores: dict[str, float] = {}
    for name, info in catalog.tables.items():
        score = 0.0
        parts = set(name.split("_"))
        # table-name token overlap (e.g. "leave" -> leave_requests)
        score += 3.0 * len(parts & token_set)
        # column-name token overlap
        col_tokens: set[str] = set()
        for c in info.columns:
            col_tokens |= set(c.name.split("_"))
        score += 0.5 * len(col_tokens & token_set)
        if score:
            scores[name] = score
    # synonym map (English + Roman Urdu business terms)
    for token in token_set:
        for table in get_term_table_synonyms().get(token, []):
            if table in catalog.tables:
                scores[table] = scores.get(table, 0.0) + 4.0
    # multi-word synonym keys (e.g. "leave balance" handled by tokens anyway)
    return scores


def _join_path(catalog: Catalog, start: str, goal: str, allowed: set[str] | None = None) -> list[str] | None:
    """BFS over the FK graph; returns the table path start..goal or None."""
    if start == goal:
        return [start]
    queue: deque[list[str]] = deque([[start]])
    seen = {start}
    while queue:
        path = queue.popleft()
        for nxt in sorted(catalog.neighbours(path[-1])):
            if nxt in seen or (allowed is not None and nxt not in allowed):
                continue
            new_path = path + [nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            queue.append(new_path)
    return None


def _cosine(a, b):
    if len(a) != len(b):
        return 0.0
    norm = math.sqrt(sum(x*x for x in a) * sum(x*x for x in b))
    return sum(x*y for x, y in zip(a, b)) / norm if norm else 0.0


@lru_cache(maxsize=12)
def _schema_vectors(descriptions: tuple[str, ...], model_name: str):
    from app.rag.embeddings import get_embedder
    return get_embedder().embed(list(descriptions))


def _semantic_scores(question: str, catalog: Catalog, role: Role) -> dict[str, float]:
    from app.rag.embeddings import get_embedder
    names = sorted(t for t in catalog.tables if catalog.role_can_access_table(role, t))
    descriptions = tuple(
        "table " + name.replace("_", " ") + "; columns: " +
        ", ".join(c.name.replace("_", " ") for c in catalog.visible_columns(role, name))
        for name in names
    )
    if not descriptions:
        return {}
    vectors = _schema_vectors(descriptions, get_settings().embedding_model)
    query = get_embedder().embed([question])[0]
    return {name: _cosine(query, vec) for name, vec in zip(names, vectors)}


def link_schema(question: str, catalog: Catalog | None = None,
                *, role: Role | None = None, expanded_search: bool = False) -> LinkedSchema:
    catalog = catalog or load_catalog()
    scores = _score_tables(question, catalog)
    allowed = {t for t in catalog.tables if role is None or catalog.role_can_access_table(role, t)}
    lexical = sorted(((n, s) for n, s in scores.items() if n in allowed),
                     key=lambda kv: (-kv[1], kv[0]))
    budget = min(len(allowed), MAX_TABLES if expanded_search else INITIAL_TABLES)
    selected: list[str] = [name for name, s in lexical if s >= 3.0][:budget]
    if role is not None and get_settings().schema_semantic_enabled:
        try:
            semantic = _semantic_scores(question, catalog, role)
            ranked = sorted(semantic.items(), key=lambda kv: (-kv[1], kv[0]))
            for name, score in ranked[:budget]:
                if name in allowed and score >= get_settings().schema_min_semantic_score:
                    scores[name] = scores.get(name, 0.0) + 2.0 * score
                    if name not in selected and len(selected) < budget:
                        selected.append(name)
        except Exception:
            pass  # Preserve lexical retrieval if embeddings are unavailable.
    if not selected and lexical:
        selected = [lexical[0][0]]
    # FK expansion: connect selected tables through intermediate tables so
    # the LLM receives complete join paths.
    expanded = list(selected)
    for i, a in enumerate(selected):
        for b in selected[i + 1:]:
            path = _join_path(catalog, a, b, allowed)
            if path:
                for mid in path[1:-1]:
                    if mid not in expanded:
                        expanded.append(mid)
    # one-hop neighbours of strong matches help with FK lookups (e.g. users->roles)
    for name in list(expanded):
        for nb in sorted(catalog.neighbours(name)):
            if nb in allowed and scores.get(nb, 0) >= 3.0 and nb not in expanded:
                expanded.append(nb)
    # Preserve discovered bridge tables; do not truncate a valid graph path.
    edges = [
        e for e in catalog.join_edges() if e[0] in expanded and e[2] in expanded
    ]
    return LinkedSchema(tables=expanded, scores={k: scores.get(k, 0.0) for k in expanded},
                        join_paths=edges)
