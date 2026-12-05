"""Verified question-SQL example registry (spec §5.12).

Approved examples live in verified_examples.json next to this module.
Retrieval is lexical (token overlap between the question and the example
question + its tables), which is sufficient at this registry size; the
retrieved examples are injected into the generation prompt as few-shot
guidance. They assist generation — they never replace dynamic SQL
generation, and held-out evaluation questions are kept out of the registry.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from app.company.registry import get_company_profile, resolve_path
_TOKEN = re.compile(r"[^\W]+", re.UNICODE)


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


@lru_cache
def load_examples() -> list[dict]:
    path = get_company_profile().examples_path
    if path is None:
        return []
    data = json.loads(resolve_path(path).read_text(encoding="utf-8"))
    return data.get("examples", [])


def retrieve_examples(question: str, tables: list[str], limit: int = 5, *, role=None) -> list[dict]:
    q_tokens = _tokens(question)
    table_set = set(tables)
    scored: list[tuple[float, dict]] = []
    for ex in load_examples():
        if not set(ex.get("tables", [])).issubset(table_set):
            continue
        if role is not None:
            from app.text_to_sql.validator import validate_sql
            checked = validate_sql(ex["sql"], role)
            if not checked.ok or not set(checked.tables).issubset(table_set):
                continue
        ex_tokens = _tokens(ex["question"])
        overlap = len(q_tokens & ex_tokens)
        table_bonus = 2.0 * len(table_set & set(ex.get("tables", [])))
        score = overlap + table_bonus
        if score > 0:
            scored.append((score, ex))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [ex for _score, ex in scored[:limit]]
