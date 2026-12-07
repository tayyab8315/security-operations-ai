"""Bounded recovery for model-generated structured decisions.

Retry the original authorized input with schema/validation feedback. Never
log raw model output, user text, exception messages, SQL, or credentials.
Provider errors are not retried here: the gateway owns provider failover.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pydantic import ValidationError
from app.core.errors import AppError
from app.core.logging import get_logger

log = get_logger("llm.structured")


@dataclass
class DecisionResult:
    value: object
    attempts: int
    repaired: bool


class DecisionFailure(Exception):
    def __init__(self, category: str, attempts: int, codes: tuple[str, ...]):
        super().__init__(category)
        self.category = category
        self.attempts = attempts
        self.codes = codes


class DecisionValidationError(ValueError):
    """Explicit application validation feedback, not raw exception content."""
    def __init__(self, *codes):
        self.codes = tuple(code for code in codes if re.fullmatch(r"[a-zA-Z0-9_]{1,120}", code))[:12]
        super().__init__("Structured decision failed validation")


def validation_codes(exc):
    if isinstance(exc, DecisionValidationError):
        return exc.codes or ("decision_validation_failed",)
    if isinstance(exc, ValidationError):
        # Pydantic input/ctx/loc may contain user values or arbitrary keys.
        return tuple(sorted({err["type"] for err in exc.errors(
            include_input=False, include_context=False, include_url=False
        )}))[:12]
    if isinstance(exc, AppError):
        status = re.search(r"\bHTTP ([1-5][0-9]{2})\b", exc.message)
        return (type(exc).__name__,) + (("http_" + status.group(1),) if status else ())
    return (type(exc).__name__,)


def decode_object(content):
    if not isinstance(content, str):
        raise TypeError("Expected JSON text")
    text = content.strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = re.sub(r"^" + fence + r"(?:json)?\s*\n?", "", text, count=1, flags=re.I)
        text = re.sub(r"\s*" + fence + r"$", "", text)
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def decide(*, call, messages, model, stage, check=None, request_id="-"):
    """One initial attempt and one format/validation repair; fail closed."""
    schema = json.dumps(model.model_json_schema(), ensure_ascii=False)
    codes = ()
    for attempt in (1, 2):
        prompt = [dict(message) for message in messages]
        prompt[0]["content"] += (
            "\nReturn one JSON object conforming to this JSON Schema. "
            "Use null only where the schema permits it. Do not invent field names.\n" + schema
        )
        if attempt == 2:
            prompt[0]["content"] += (
                "\nThe previous output failed validation (" + ", ".join(codes)
                + "). Re-evaluate the original request and regenerate a valid object. "
                "Do not change the user intent just to satisfy the schema."
            )
        try:
            body = call(prompt)
            value = model.model_validate(decode_object(body["choices"][0]["message"]["content"]))
            if check is not None:
                check(value)
            return DecisionResult(value, attempt, attempt > 1)
        except AppError as exc:
            codes = validation_codes(exc)
            log.warning("decision_failure stage=%s request_id=%s attempt=%s category=provider_error codes=%s",
                        stage, request_id, attempt, ",".join(codes))
            raise DecisionFailure("provider_error", attempt, codes) from None
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            codes = validation_codes(exc)
            log.warning("decision_failure stage=%s request_id=%s attempt=%s category=invalid_output codes=%s",
                        stage, request_id, attempt, ",".join(codes))
    raise DecisionFailure("invalid_output", 2, codes)
