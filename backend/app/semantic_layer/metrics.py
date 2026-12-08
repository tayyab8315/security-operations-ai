"""Machine-readable confirmed business metrics, independent of question wording."""
from pydantic import BaseModel, ConfigDict, Field, field_validator

MetricId = str  # Registered IDs are checked against active company metadata.

from app.company.registry import get_company_profile

METRICS = get_company_profile().metrics


def get_metrics():
    return get_company_profile().metrics


def confirmed_metric(value):
    """An unregistered metric is not a confirmed business rule."""
    if isinstance(value, str) and value not in get_metrics():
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
