"""Optional local multilingual schema ranking, never an authorization filter."""
from __future__ import annotations
from functools import lru_cache
import json
import math


@lru_cache(maxsize=8)
def _vectors(descriptions, model):
    from app.rag.embeddings import get_embedder
    return get_embedder().embed(list(descriptions))


def rank_metadata(question, metadata, *, embed=None):
    names = sorted(metadata)
    if not names:
        return []
    descriptions = tuple(name.replace("_", " ") + " " + json.dumps({
        "columns": metadata[name]["columns"],
        "description": metadata[name].get("reviewed_description", {}),
        "relationships": metadata[name].get("foreign_key_groups", []),
    }, ensure_ascii=False, sort_keys=True) for name in names)
    if embed is None:
        from app.core.config import get_settings
        from app.rag.embeddings import get_embedder
        vectors = _vectors(descriptions, get_settings().embedding_model)
        query = get_embedder().embed([question])[0]
    else:
        vectors = embed(list(descriptions))
        query = embed([question])[0]
    def score(v):
        if len(v) != len(query):
            return 0.0
        norm = math.sqrt(sum(x*x for x in v) * sum(x*x for x in query))
        return sum(x*y for x,y in zip(v,query))/norm if norm else 0.0
    return [name for name, _ in sorted(zip(names, map(score,vectors)), key=lambda item: (-item[1], item[0]))]


def rank_for_selection(question, metadata):
    from app.core.config import get_settings
    if not get_settings().semantic_schema_rank_enabled:
        return []
    try:
        return rank_metadata(question, metadata)[:12]
    except Exception:
        # Provider/model/cache failure never hides authorized tables.
        return []
