"""Bounded HTTP retry policy. No provider body or credentials retained."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.core.errors import AppError
from app.llm.budget import remaining_seconds, claim_turn_attempt


class AttemptBudgetExceeded(AppError):
    def __init__(self):
        super().__init__("LLM HTTP attempt budget exhausted")


@dataclass
class AttemptBudget:
    limit: int
    used: int = 0

    def available(self):
        return self.limit == 0 or self.used < self.limit

    def claim(self):
        remaining_seconds()
        if not self.available():
            raise AttemptBudgetExceeded()
        claim_turn_attempt()
        self.used += 1


def retry_after_seconds(headers, *, now=None):
    """Parse RFC Retry-After delta seconds or HTTP-date; ignore bad values."""
    raw = headers.get("Retry-After") if headers else None
    if not isinstance(raw, str) or len(raw) > 128:
        return None
    raw = raw.strip()
    try:
        if re.fullmatch(r"[0-9]+", raw):
            seconds = float(raw)
        else:
            date = parsedate_to_datetime(raw)
            if date.tzinfo is None:
                return None
            seconds = (date - (now or datetime.now(timezone.utc))).total_seconds()
        return max(0.0, seconds) if math.isfinite(seconds) else None
    except (ValueError, TypeError, OverflowError):
        return None


def retry_delay(attempt, retry_after, *, max_wait):
    """Never retry earlier than an explicit provider hint.

    A delay exceeding the local wait cap or remaining turn time is
    declined, allowing the caller to consider another configured model.
    """
    delay = max(float(2 ** min(attempt, 10)), retry_after or 0.0)
    remaining = remaining_seconds()
    if delay > max_wait or remaining is not None and delay >= remaining:
        return None
    return delay
