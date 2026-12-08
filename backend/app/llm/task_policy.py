"""Validated operator-defined routing policies for logical LLM tasks.

Task policies can restrict the configured provider/model routes and tighten
global budgets. They never accept user or model-generated routing data.
"""
from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator
from typing import Literal

TASKS = ("routing", "planning", "sql", "rag", "verification", "response")
PROVIDERS = ("openrouter", "gemini")


class TaskPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    providers: tuple[Literal["openrouter", "gemini"], ...] | None = None
    openrouter_models: tuple[StrictStr, ...] | None = None
    gemini_models: tuple[StrictStr, ...] | None = None
    http_attempt_limit: StrictInt | None = Field(default=None, ge=1, le=100)
    input_budget_bytes: StrictInt | None = Field(default=None, ge=1, le=50_000_000)

    @field_validator("providers", "openrouter_models", "gemini_models")
    @classmethod
    def validate_order(cls, value):
        if value is None:
            return value
        if not value or len(set(value)) != len(value):
            raise ValueError("Policy lists must be nonempty and unique")
        if len(value) > 4 or any(not x.strip() or x != x.strip() for x in value):
            raise ValueError("Invalid policy list")
        return value


@dataclass(frozen=True)
class ResolvedTaskPolicy:
    routes: tuple[tuple[str, tuple[str, ...]], ...]
    http_attempt_limit: int
    input_budget_bytes: int


def tighter_limit(global_limit, task_limit):
    return global_limit if task_limit is None else min(global_limit, task_limit) if global_limit else task_limit


def validate_task_policies(policies):
    if any(task not in TASKS for task in policies):
        raise ValueError("Unknown LLM task in policy configuration")
    return policies


def resolve_task_policy(settings, task):
    if task not in TASKS:
        raise ValueError("Unknown LLM task")
    policy = settings.llm_task_policies.get(task, TaskPolicy())
    # Revalidate even if a settings copy or runtime code bypassed validation.
    policy = TaskPolicy.model_validate(policy.model_dump() if isinstance(policy, TaskPolicy) else policy)
    order = policy.providers or (settings.primary_provider, *(
        p for p in PROVIDERS if p != settings.primary_provider))
    routes = []
    for provider in order:
        if not settings.provider_configured(provider):
            continue
        primary = settings.model_for_provider(provider, task)
        raw = getattr(settings, provider + "_fallback_models")
        models = tuple(dict.fromkeys([primary] + [m.strip() for m in raw.split(",") if m.strip()]))[:4]
        allowed = getattr(policy, provider + "_models")
        if allowed is not None:
            # This is an allowlist, not a way to introduce unconfigured models.
            models = tuple(model for model in models if model in allowed)
        if models:
            routes.append((provider, models))
    return ResolvedTaskPolicy(tuple(routes),
        tighter_limit(settings.llm_http_attempt_limit, policy.http_attempt_limit),
        tighter_limit(settings.llm_input_budget_bytes, policy.input_budget_bytes))
