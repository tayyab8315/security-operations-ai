"""Route-specific presentation rules; independent of the LLM critic."""
from __future__ import annotations

import re
from app.llm.prompt_registry import compose_prompt

_ROUTE_RULES = {route: "response.format_" + route for route in ("database", "documents", "hybrid")}


def route_instructions(route: str) -> str:
    return compose_prompt(_ROUTE_RULES.get(route, "response.format_default"))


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
