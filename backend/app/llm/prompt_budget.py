"""Provider-independent input-size guard; not a tokenizer or context-window estimate."""
from __future__ import annotations

import json
from dataclasses import dataclass

from app.core.errors import AppError


class PromptBudgetExceeded(AppError):
    status_code = 413
    code = "prompt_budget_exceeded"

    def __init__(self):
        super().__init__("The request exceeds the configured AI input size limit.")


@dataclass(frozen=True)
class PromptSize:
    message_bytes: int
    tool_bytes: int

    @property
    def total_bytes(self):
        return self.message_bytes + self.tool_bytes


def measure_prompt(messages, tools=None):
    """Measure UTF-8 serialized input, including schemas, history and tools.

    No input text or digest is retained. JSON encoding failures propagate
    rather than allowing an unmeasurable request to bypass the guard.
    """
    def size(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                              allow_nan=False).encode("utf-8"))

    return PromptSize(size(messages), size(tools) if tools is not None else 0)


def check_prompt_budget(messages, tools=None, *, limit):
    measured = measure_prompt(messages, tools)
    if limit > 0 and measured.total_bytes > limit:
        raise PromptBudgetExceeded()
    return measured
