"""Cooperative per-turn deadline shared by gateway retries and SQL execution."""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import monotonic
from app.core.errors import AppError

_deadline: ContextVar[float | None] = ContextVar("llm_turn_deadline", default=None)
_resources = ContextVar("llm_turn_resources", default=None)


class TurnBudgetExceeded(AppError):
    def __init__(self):
        super().__init__("Request processing budget exhausted")


class TurnResourceExceeded(AppError):
    code = "turn_resource_exhausted"

    def __init__(self):
        super().__init__("Request LLM resource budget exhausted")


class TurnResources:
    """Mutable counters shared by copied contexts, never shared across turns."""
    def __init__(self, attempt_limit=0, token_limit=0):
        self.attempt_limit = attempt_limit
        self.token_limit = token_limit
        self._lock = Lock()
        self._attempts = 0
        self._prompt_tokens = 0
        self._completion_tokens = 0
        self._responses = 0
        self._unknown_usage = 0
        self._blocked = 0

    def claim(self):
        with self._lock:
            if ((self.attempt_limit and self._attempts >= self.attempt_limit)
                    or (self.token_limit and self._prompt_tokens + self._completion_tokens >= self.token_limit)):
                self._blocked += 1
                raise TurnResourceExceeded()
            self._attempts += 1

    def record(self, usage):
        # Provider usage is advisory. Never infer zero-cost from missing data.
        p, c = usage.get("prompt_tokens"), usage.get("completion_tokens")
        valid = lambda n: type(n) is int and n >= 0
        with self._lock:
            self._responses += 1
            if not valid(p) or not valid(c):
                self._unknown_usage += 1
            self._prompt_tokens += p if valid(p) else 0
            self._completion_tokens += c if valid(c) else 0

    def snapshot(self):
        with self._lock:
            return {"http_attempt_limit": self.attempt_limit, "http_attempts": self._attempts,
                    "reported_token_limit": self.token_limit, "reported_prompt_tokens": self._prompt_tokens,
                    "reported_completion_tokens": self._completion_tokens,
                    "responses_with_missing_usage": self._unknown_usage,
                    "successful_http_responses": self._responses,
                    "blocked_attempts": self._blocked}


@contextmanager
def turn_budget(seconds, *, attempt_limit=0, token_limit=0):
    end = monotonic() + seconds
    previous = _deadline.get()
    token = _deadline.set(min(end, previous) if previous is not None else end)
    resources = _resources.get()
    # Nested SQL/revalidation paths must not reset the outer turn's counters.
    resource_token = None
    if resources is None:
        resources = TurnResources(attempt_limit, token_limit)
        resource_token = _resources.set(resources)
    try:
        yield resources
    finally:
        if resource_token is not None:
            _resources.reset(resource_token)
        _deadline.reset(token)


def claim_turn_attempt():
    resources = _resources.get()
    if resources is not None:
        resources.claim()


def record_turn_usage(usage):
    resources = _resources.get()
    if resources is not None:
        resources.record(usage)


def remaining_seconds():
    end = _deadline.get()
    if end is None:
        return None
    remaining = end - monotonic()
    if remaining <= 0:
        raise TurnBudgetExceeded()
    return remaining


def bounded_timeout(seconds):
    remaining = remaining_seconds()
    return min(seconds, remaining) if remaining is not None else seconds


def check_retry_delay(seconds):
    remaining = remaining_seconds()
    if remaining is not None and remaining <= seconds:
        raise TurnBudgetExceeded()
