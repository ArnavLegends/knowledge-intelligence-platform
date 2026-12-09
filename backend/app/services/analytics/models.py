"""Validated Pydantic schemas for deterministic structured-data analytics."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.intelligence.execution import ExecutionRecord


class FilterOp(StrEnum):
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    CONTAINS = "contains"


class AggregateOp(StrEnum):
    SUM = "sum"
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"
    MAX = "max"
    COUNT = "count"
    DISTINCT_COUNT = "distinct_count"
    STD = "std"
    VARIANCE = "var"
    PERCENTILE = "percentile"


class FilterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(..., min_length=1, max_length=128)
    op: FilterOp
    value: str | int | float


class AnalyticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(..., min_length=1, max_length=128)
    operation: Literal[
        "inspect",
        "describe",
        "aggregate",
        "group_by",
        "correlation",
        "filter",
        "period_comparison",
        "top_n",
        "duplicates",
        "quality",
    ]
    sheet_name: str | None = Field(default=None, max_length=128)
    column: str | None = Field(default=None, max_length=128)
    group_col: str | None = Field(default=None, max_length=128)
    value_col: str | None = Field(default=None, max_length=128)
    col_b: str | None = Field(default=None, max_length=128)
    op: AggregateOp = AggregateOp.SUM
    filters: list[FilterSpec] = Field(default_factory=list, max_length=8)
    offset: int = Field(default=0, ge=0, le=20_000)
    limit: int = Field(default=25, ge=1, le=100)
    percentile: float = Field(default=50, ge=0, le=100, allow_inf_nan=False)
    descending: bool = True


class AnalyticsResult(BaseModel):
    """Typed deterministic calculation result."""

    calculation_id: str
    operation: str
    document_id: str = ""
    sheet_name: str | None = None
    source_version: int | None = None
    source_generation: str | None = None
    row_count: int = 0
    row_scope: dict[str, Any] = Field(default_factory=dict)
    filters: list[FilterSpec] = Field(default_factory=list)
    is_complete: bool = True
    values: dict[str, Any] = Field(default_factory=dict)
    table_rows: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution: ExecutionRecord | None = None
