"""Company-specific semantic metadata loaded from the reviewed profile.

Compatibility exports retain the existing security engine interfaces.
"""
from __future__ import annotations

from app.company.registry import get_company_profile

CONFIRMED = "CONFIRMED"
INFERRED = "INFERRED"
UNCONFIRMED = "UNCONFIRMED"

_profile = get_company_profile()
DEFINITIONS = _profile.definitions
STATUS_VOCABULARIES = _profile.status_vocabularies
SYNTHETIC_STATUS_COLUMNS = set(_profile.synthetic_status_columns)
SYNTHETIC_STATUS_TABLES = {c.split(".")[0] for c in SYNTHETIC_STATUS_COLUMNS}
TERM_TABLE_SYNONYMS = _profile.term_table_synonyms


def get_definitions():
    return get_company_profile().definitions


def get_status_vocabularies():
    return get_company_profile().status_vocabularies


def get_synthetic_status_columns():
    return set(get_company_profile().synthetic_status_columns)


def get_term_table_synonyms():
    return get_company_profile().term_table_synonyms


def definitions_for_terms(terms: list[str]) -> list[dict]:
    """Definitions whose term/aliases overlap the given question terms."""
    lowered = [t.lower() for t in terms]
    out = []
    for d in get_definitions():
        keys = [d["term"], *d.get("aliases", [])]
        if any(k.lower() in lowered or any(k.lower() in t for t in lowered) for k in keys):
            out.append(d)
    return out


def relevant_definitions(question: str) -> list[dict]:
    """Definitions relevant to a free-text question (substring match)."""
    q = question.lower()
    out = []
    for d in get_definitions():
        keys = [d["term"], *d.get("aliases", [])]
        if any(k.lower() in q for k in keys):
            out.append(d)
    return out
