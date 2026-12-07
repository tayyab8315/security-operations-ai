"""Cooperative per-turn deadline shared by gateway retries and SQL execution."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from app.core.errors import AppError

_deadline: ContextVar[float | None] = ContextVar("llm_turn_deadline", default=None)


class TurnBudgetExceeded(AppError):
    def __init__(self):
        super().__init__("Request processing budget exhausted")


@contextmanager
def turn_budget(seconds):
    end = monotonic() + seconds
    previous = _deadline.get()
    token = _deadline.set(min(end, previous) if previous is not None else end)
    try:
        yield
    finally:
        _deadline.reset(token)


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
