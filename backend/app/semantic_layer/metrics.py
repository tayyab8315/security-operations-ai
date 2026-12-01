"""Machine-readable confirmed business metrics, independent of question wording."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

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


class DataIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: str = ""
    entity: str = ""
    requested_filters: list[str] = Field(default_factory=list, max_length=40)
    dimensions: list[str] = Field(default_factory=list, max_length=20)
    date_range: str | None = None
    simple_metric: MetricId | None = None
