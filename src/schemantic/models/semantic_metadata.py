from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

QualifiedTable = Annotated[
    str,
    Field(pattern=r"^[^.]+\.[^.]+$"),
]

QualifiedColumn = Annotated[
    str,
    Field(pattern=r"^[^.]+\.[^.]+\.[^.]+$"),
]

MetricUnit = Literal[
    "usd",
    "count",
    "percent",
    "ratio",
    "days",
    "units",
    "stars",
]


class MetricDefinition(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    metric_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")

    display_name: str
    description: str

    aliases: tuple[str, ...] = ()

    unit: MetricUnit

    base_table: QualifiedTable
    grain: str

    calculation: str

    filters: tuple[str, ...] = ()

    required_columns: tuple[QualifiedColumn, ...] = Field(min_length=1)

    time_columns: tuple[QualifiedColumn, ...] = ()

    join_rules: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        required = set(self.required_columns)

        if not set(self.time_columns).issubset(required):
            raise ValueError("Time columns must appear in required columns")

        if not any(column.rsplit(".", 1)[0] == self.base_table for column in required):
            raise ValueError("Base table must appear in required columns")

        return self


class SemanticCatalog(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    catalog_version: Literal[1] = 1

    business_name: str
    currency: Literal["USD"]

    dataset_as_of: datetime

    metrics: tuple[MetricDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_metric_ids(self) -> Self:
        metric_ids = [metric.metric_id for metric in self.metrics]

        if len(metric_ids) != len(set(metric_ids)):
            raise ValueError("Duplicate metric IDs")

        return self

    def get_metric(
        self,
        metric_id: str,
    ) -> MetricDefinition:
        for metric in self.metrics:
            if metric.metric_id == metric_id:
                return metric

        raise KeyError(f"Unknown metric: {metric_id}")
