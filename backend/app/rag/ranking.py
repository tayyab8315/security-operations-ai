"""Local candidate fusion and reranking; operates only on authorized hits."""
from __future__ import annotations
import re

_STOP = {"a", "an", "the", "is", "are", "of", "to", "in", "for", "what", "how", "and", "does", "do"}

def _terms(value):
    return set(re.findall(r"[^\W_]+", str(value).lower())) - _STOP

def merge_candidates(*groups):
    merged = {}
    for group in groups:
        for row in group:
            key = row.get("point_id") or (row.get("doc_id"), row.get("chunk_id"))
            if key not in merged:
                merged[key] = dict(row)
            else:
                prev = merged[key]
                for field in ("dense_score", "rrf_score"):
                    values = [v for v in (prev.get(field), row.get(field)) if v is not None]
                    if values:
                        prev[field] = max(values)
    return list(merged.values())

def rerank(question, candidates, limit):
    terms = _terms(question)
    def score(row):
        text = _terms(row.get("text", ""))
        title = _terms(str(row.get("title", "")) + " " + str(row.get("section", "")))
        lexical = len(terms & text) / max(len(terms), 1)
        headings = len(terms & title) / max(len(terms), 1)
        dense = max(0.0, min(1.0, row.get("dense_score") or 0.0))
        fused = max(0.0, min(1.0, (row.get("rrf_score") or 0.0) * 31))
        return .45 * dense + .35 * fused + .15 * lexical + .05 * headings
    ranked = sorted(candidates, key=score, reverse=True)
    return [{**r, "rerank_score": round(score(r), 6)} for r in ranked[:limit]]
