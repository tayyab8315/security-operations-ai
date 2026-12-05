"""Reviewed, company-specific benchmark manifests; no model reference SQL."""
from pathlib import Path
import json
from pydantic import BaseModel, ConfigDict, Field


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    category: str = Field(min_length=1,max_length=100)
    question: str = Field(min_length=1,max_length=4000)
    reference_sql: str = Field(min_length=1,max_length=20000)


def read_manifest(path: Path, *, expected_count=None):
    raw=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw,list) or not 1 <= len(raw) <= 2000:
        raise ValueError("Invalid benchmark manifest size")
    cases=[BenchmarkCase.model_validate(item).model_dump() for item in raw]
    if expected_count is not None and len(cases)!=expected_count:
        raise ValueError("Unexpected benchmark case count")
    if len({c["id"] for c in cases})!=len(cases) or len({c["question"].strip().casefold() for c in cases})!=len(cases):
        raise ValueError("Duplicate benchmark ID or question")
    return cases
