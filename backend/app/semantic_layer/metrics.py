"""Machine-readable confirmed business metrics, independent of question wording."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

MetricId = Literal["active_guard_count", "active_employee_count", "deployed_guard_count"]

METRICS = {
    "active_guard_count": {
        "description": "Count all guards still employed, whether assigned or not.",
        "root": "users", "filters": {"role_id": 3, "status": 1},
        "required_tables": ["users"],
    },
    "active_employee_count": {
        "description": "Count all employees still with the company.",
        "root": "users", "filters": {"status": 1},
        "required_tables": ["users"],
    },
    "deployed_guard_count": {
        "description": "Count distinct still-employed guards with deployed assignments.",
        "root": "users", "filters": {"role_id": 3, "status": 1},
        "assignment_filters": {"status": "deployed"},
        "required_tables": ["users", "shift_assignments"],
    },
}


def confirmed_metric(value):
    """An unregistered metric is not a confirmed business rule."""
    if isinstance(value, str) and value not in METRICS:
        return None
    return value


class DataIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: str = ""
    entity: str = ""
    requested_filters: list[str] = Field(default_factory=list, max_length=40)
    dimensions: list[str] = Field(default_factory=list, max_length=20)
    date_range: str | None = None
    simple_metric: MetricId | None = None

    @field_validator("simple_metric", mode="before")
    @classmethod
    def registered_metric_only(cls, value):
        return confirmed_metric(value)

    @field_validator("operation", "entity", mode="before")
    @classmethod
    def optional_text(cls, value):
        return "" if value is None else value

    @field_validator("requested_filters", "dimensions", mode="before")
    @classmethod
    def optional_list(cls, value):
        return [] if value is None else value
