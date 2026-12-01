"""Structured natural-language query plan (spec §5.5).

The LLM must return its plan together with the SQL as one structured JSON
object; the plan is validated with this Pydantic model before the SQL is
trusted. If the model flags material ambiguity (needs_clarification), the
engine returns a clarification instead of executing a guess.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

_INTENTS = {"count", "list", "aggregate", "detail", "comparison"}


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return [str(value)]


class QueryPlan(BaseModel):
    intent: Literal["count", "list", "aggregate", "detail", "comparison"] = "list"
    entities: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    date_range: str | None = None
    aggregation: str | None = None
    tables: list[str] = Field(default_factory=list)
    expected_columns: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification: str | None = None

    @field_validator("intent", mode="before")
    @classmethod
    def _map_intent(cls, value: Any) -> str:
        text = str(value or "list").lower().strip()
        if text not in _INTENTS:
            raise ValueError("unsupported query intent")
        return text

    @field_validator(
        "entities", "metrics", "dimensions", "filters", "tables", "expected_columns",
        mode="before",
    )
    @classmethod
    def _coerce_lists(cls, value: Any) -> list[str]:
        return _as_str_list(value)

    @field_validator("date_range", "aggregation", "clarification", mode="before")
    @classmethod
    def _coerce_optional_str(cls, value: Any) -> str | None:
        return None if value is None else str(value)


class PlanAndSQL(BaseModel):
    """The full structured LLM output: plan + one MariaDB SELECT statement.

    `sql` may arrive as null (models do this when they lean towards a
    clarification); it is coerced to "" and the engine decides — clarify
    only when the plan explicitly asks, otherwise correct-and-retry.
    """

    plan: QueryPlan
    sql: str = ""

    @field_validator("sql", mode="before")
    @classmethod
    def _coerce_sql(cls, value: Any) -> str:
        return "" if value is None else str(value)
