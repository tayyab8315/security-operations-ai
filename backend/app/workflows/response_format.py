"""Route-specific presentation rules; independent of the LLM critic."""
from __future__ import annotations

import re

_ROUTE_RULES = {
    "database": (
        "This is a database-only answer. Answer naturally from database records only. "
        "Do not use Database Facts, Document Facts, Sources, or similar section headings. "
        "Do not mention document retrieval, policies without evidence, or missing document evidence. "
        "The interface already renders the database rows as a table; give a concise relevant "
        "summary, not another table or a row-by-row repetition. For a single count or value, state it directly."
    ),
    "documents": (
        "This is a documents-only answer. Use only retrieved document passages, "
        "cite their [n] markers, and do not include database headings or discuss missing database data."
    ),
    "hybrid": (
        "This is a hybrid answer. Clearly distinguish database records from document evidence. "
        "Cite document passages with their [n] markers. If one requested source has no evidence, "
        "state that limitation only for that part. Do not repeat database rows as a second table."
    ),
}


def route_instructions(route: str) -> str:
    return _ROUTE_RULES.get(route, "Answer concisely and naturally.")


def route_format_error(route: str, draft: str) -> str | None:
    """Reject common out-of-route headings/boilerplate, not arbitrary source words."""
    if route not in ("database", "documents"):
        return None
    # Normalize Markdown wrappers, including inline bold headings in model output.
    plain = re.sub(r"[*_#\x60\\]", "", draft).casefold()
    plain = re.sub(r"\s+", " ", plain)
    if route == "database":
        forbidden = (
            r"\b(?:database|document|documents)\s+(?:facts|evidence|findings)\b",
            r"\b(?:document|documents)\s*:\s*(?:no|none|insufficient|not)\b",
            r"\b(?:no|insufficient)\s+(?:additional\s+)?document(?:s|ary)?\s+(?:information|evidence|facts|data)\b",
            r"\b(?:sources|document sources|citations)\s*:",
            r"\bدستاویزی\s+(?:حقائق|شواہد)\b",
        )
        if re.search(r"(?m)^\s*\|.+\|\s*$", draft):
            return "The interface renders SQL rows; do not output another Markdown table."
        if re.search(r"\[\d+\]", draft):
            return "Database-only answers must not include document citation markers."
    else:
        forbidden = (
            r"\bdatabase\s+(?:facts|evidence|findings)\b",
            r"\bdatabase\s*:\s*(?:no|none|insufficient|not)\b",
            r"\b(?:no|insufficient)\s+database\s+(?:information|evidence|facts|data)\b",
        )
    if any(re.search(pattern, plain) for pattern in forbidden):
        return "Use only the selected route's answer format; remove irrelevant source headings and boilerplate."
    return None
