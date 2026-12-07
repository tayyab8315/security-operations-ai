"""Request-local retry decisions, never an authorization or approval cache."""
from __future__ import annotations

import hashlib
import json
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from app.llm.structured import decide


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: StrictBool
    reason: str = Field(min_length=1, max_length=2000)
    requirements_conflict: StrictBool = False
    correction_reason: str | None = Field(default=None, max_length=2000)
    revised_requirements: dict | None = None


def review_candidate(call, messages):
    # Repair malformed reviewer output once, with identical authorized
    # context. A negative but well-formed verdict is not a format error.
    return decide(call=call, messages=messages, model=ReviewDecision,
                  stage="independent_sql_review").value.model_dump()


def review_fingerprint(messages):
    """Exact review input, not fuzzy SQL similarity or normalized literals."""
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def should_reselect(stage, codes, *, already_reselected, locked_metric):
    """Only a schema-scope failure warrants an expensive full reselection.

    A format error, aggregation proof, SQL syntax or database outage is
    not evidence that different tables are required. An explicit missing
    table in a typed obligation is also a schema-selection signal.
    """
    if already_reselected or locked_metric is not None:
        return False
    return bool({"selected_schema_mismatch", "required_schema_missing"} & set(codes))


def required_physical_tables(requirements):
    if requirements is None:
        return set()
    names = {item.table for item in requirements.physical_aggregates}
    if requirements.physical_grouping:
        names.update(d.table for d in requirements.physical_grouping.dimensions)
    names.update(item.table for item in requirements.physical_predicates)
    for item in requirements.physical_existence:
        names.update((item.root_table,item.related_table))
    return names
