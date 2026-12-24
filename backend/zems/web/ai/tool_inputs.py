from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...spatial import Identifier

MetricKey = Annotated[str, Field(min_length=1, max_length=64)]


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RecentHistory(ToolInput):
    hours: int = Field(default=1, ge=1, le=24)


class ListMonitoringPoints(ToolInput):
    name: str | None = Field(default=None, min_length=1, max_length=80, description="Case-insensitive name filter")
    offset: int = Field(default=0, ge=0, le=256)
    limit: int = Field(default=20, ge=1, le=50)


class PointSelection(ToolInput):
    metric: MetricKey = Field(description="Metric key from list_monitoring_points, for example temperature")
    probe_ids: list[Identifier] | None = Field(default=None, min_length=1, max_length=20,
                                              description="Layout point IDs. Omit for all bound points.")


class GetPointReadings(PointSelection):
    limit: int = Field(default=10, ge=1, le=20)
    order: Literal["layout", "highest", "lowest"] = "layout"


class AnalyzePointHistory(PointSelection):
    hours: int = Field(default=24, ge=1, le=168, description="Lookback in hours, clipped to configured retention")
    mode: Literal["summary", "peak", "trend"] = Field(
        default="summary", description="Use trend only with 1 to 3 explicit point IDs")
    limit: int = Field(default=20, ge=1, le=20)
    buckets: int = Field(default=24, ge=1, le=24)
    probe_revision: int | None = Field(default=None, ge=0, description="Expected layout revision from point discovery")
