"""Deterministic language detection, follow-up detection/rewriting, and a
curated Roman Urdu -> English term mapping (spec §8, §9, §4.2).

Design rule: the LLM is used for follow-up rewriting ONLY when no
deterministic rule applies. Language labels: 'urdu' (Urdu script),
'roman_urdu' (Urdu in Latin letters), 'english'.
"""
from __future__ import annotations

import re

_URDU_SCRIPT = re.compile(r"[؀-ۿݐ-ݿ]")

# Strong Roman-Urdu markers: words that (almost) never occur in English.
RU_STRONG = {
    "kitne", "kitna", "kitni", "hai", "hain", "kya", "kaun", "konsa", "konsi",
    "mein", "mai", "mujhe", "hum", "tum", "aap", "chahiye", "batao", "bataein",
    "dikhayein", "dikhao", "wala", "wali", "wale", "nahi", "nhi", "aur",
    "chutti", "chuttian", "salana", "mahina", "mahine", "dinon", "kitnay",
    "lagay", "huay", "hue", "gaya", "gayi", "raha", "rahe", "rahi", "karna",
    "krna", "sakta", "sakte", "milti", "milta", "milte", "hoti", "hota",
    "banday", "mulazim", "mulazmeen", "tankhwah", "tankhwa", "paisay",
    "alaikum", "assalam", "kese", "kesay", "theek", "shukriya", "meherbani",
}

# Weak markers: common in Roman Urdu but also plausible English fragments.
RU_WEAK = {"ka", "ki", "ke", "ko", "se", "ne", "par", "per", "ye", "wo",
           "is", "us", "in", "un", "tha", "thi", "ab", "jo", "bhi", "toh"}

_TOKEN = re.compile(r"[a-zA-Z']+")


def detect_language(text: str) -> str:
    """'urdu' if Urdu script dominates, 'roman_urdu' on marker evidence,
    else 'english'. Purely deterministic."""
    if _URDU_SCRIPT.search(text):
        return "urdu"
    tokens = [t.lower() for t in _TOKEN.findall(text)]
    if not tokens:
        return "english"
    strong = sum(1 for t in tokens if t in RU_STRONG)
    weak = sum(1 for t in tokens if t in RU_WEAK)
    if len(tokens) == 1 and tokens[0] in {"salam", "salaam", "assalam", "shukriya", "aoa"}:
        return "roman_urdu"
    if strong >= 1 and (strong + weak) >= 2:
        return "roman_urdu"
    if strong >= 2:
        return "roman_urdu"
    return "english"


# ---------------------------------------------------------------------------
# Roman Urdu -> English query expansion (fixes the Phase 4 retrieval miss:
# MiniLM does not bridge transliteration, so document retrieval for RU
# questions runs on an English expansion of the query).
# ---------------------------------------------------------------------------
RU_TO_EN: list[tuple[str, str]] = [
    (r"salana chutti\w*", "annual leave"),
    (r"chutti\w*", "leave"),
    (r"bemari ki chutti\w*", "sick leave"),
    (r"kitne din", "how many days"),
    (r"kitni|kitne|kitna|kitnay", "how many"),
    (r"mulaz\w*", "employee"),
    (r"banday|bande", "employees"),
    (r"tankhw\w*", "salary"),
    (r"mahin\w*", "month"),
    (r"saal\w*", "year"),
    (r"dinon|din\b", "days"),
    (r"milti hai|milta hai|milte hain", "entitlement get"),
    (r"kya hai|kya hain", "what is"),
    (r"batao|bataein", "tell me"),
    (r"policy|polisi", "policy"),
    (r"qawaid|qaida", "rules"),
    (r"daftar", "office"),
    (r"nokri|naukri", "job"),
    (r"chor\w*|chhor\w*", "left leave the company separation"),
    (r"istifa|isteefa", "resignation"),
    (r"hisab|hisaab", "final settlement"),
]


def expand_roman_urdu(text: str) -> str:
    """Map known Roman-Urdu terms to English. If the mapping covers the
    question's key terms, the result is usable as an English retrieval
    query; the caller decides (coverage heuristic) whether an LLM
    translation is still needed."""
    out = text.lower()
    for pattern, replacement in RU_TO_EN:
        out = re.sub(pattern, replacement, out)
    return re.sub(r"\s+", " ", out).strip(" ?.")


def ru_coverage(text: str) -> float:
    """Fraction of content tokens covered by the RU->EN mapping or already
    English. Low coverage -> caller should fall back to LLM translation."""
    tokens = [t.lower() for t in _TOKEN.findall(text)]
    if not tokens:
        return 0.0
    expanded = expand_roman_urdu(text)
    changed = expanded != re.sub(r"\s+", " ", text.lower()).strip(" ?.")
    if not changed:
        return 0.0
    leftover_ru = [t for t in _TOKEN.findall(expanded)
                   if t.lower() in RU_STRONG or t.lower() in RU_WEAK]
    return 1.0 - (len(leftover_ru) / max(len(tokens), 1))


# ---------------------------------------------------------------------------
# Follow-up handling (spec §9)
# ---------------------------------------------------------------------------
_FOLLOWUP_STARTERS = (
    "aur ", "or ", "and ", "what about", "how about", "how many of them",
    "how many of those", "un mein", "un me se", "un mein se", "unka",
    "iska", "uska", "which site", "where is he", "where is she",
    "who are they", "their names", "show me their", "show their",
    "wo kis", "ye kis", "and what", "and which", "and who", "and how",
)
_REFERENTIAL = {
    "them", "they", "their", "those", "these", "un", "unka", "unki", "unke",
    "iska", "iski", "iske", "uska", "uski", "uske", "wo", "ye", "it", "that",
    "he", "she", "his", "her", "him",
}


def is_followup(text: str) -> bool:
    t = " ".join(text.lower().strip().split())
    if any(t.startswith(s) for s in _FOLLOWUP_STARTERS):
        return True
    tokens = _TOKEN.findall(t)
    if len(tokens) <= 8 and any(tok.lower() in _REFERENTIAL for tok in tokens):
        return True
    return False


def deterministic_rewrite(current: str, history: list[dict]) -> str | None:
    """Safe carry-over rewrites for common follow-up shapes. Returns a
    standalone question, or None when no rule applies (caller may then
    use one LLM rewrite call). `history` is the conversation's message
    log; the previous USER question anchors the context."""
    prev_user = next(
        (m["text"] for m in reversed(history) if m.get("role") == "user"), None
    )
    if not prev_user:
        return None
    cur = " ".join(current.strip().split())
    low = cur.lower()
    prev_low = prev_user.lower()

    # Policy follow-up: the current message is already a full question
    # about policy/documents — it stands alone; just drop the lead-in.
    if "polic" in low or "document" in low:
        return re.sub(r"^(and|aur|or)\s+", "", cur, flags=re.I)

    # "How many of them are active?" over a deployed set.
    if "of them" in low and "active" in low and "deploy" in prev_low:
        return ("How many deployed security guards are active "
                "(still employed, users.status = 1)?")

    # "Which site is he deployed at?" over a deployed-guard context.
    if "site" in low and "deploy" in low and "deploy" in prev_low:
        return ("At which site is the active deployed security guard "
                "posted? List the site name and the guard name.")

    # "What about <Name>?" — entity swap: ask for that person's record
    # WITHOUT carrying over the previous question's filters.
    m = re.match(r"(?:what about|how about|aur)\s+(.+?)\s*\??$", cur, flags=re.I)
    if m:
        name = m.group(1).strip()
        # Only explicit employee references qualify for this deterministic rewrite.
        # Topic changes (e.g. "What about cricket?") must not become employee queries.
        if name and len(name) <= 60 and re.match(r"^(?:guard|employee|supervisor)\s+\S", name, re.I):
            return (f"Give the employment details of the employee named "
                    f"{name}: name, users.status, employment_status and "
                    f"designation. Has {name} left the company?")
    return None
