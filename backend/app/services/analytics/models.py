"""Validated Pydantic schemas for deterministic structured-data analytics."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
    MIN = "min"
    MAX = "max"
    COUNT = "count"


class FilterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(..., min_length=1, max_length=128)
    op: FilterOp
    value: str | int | float


class AnalyticsResult(BaseModel):
    """Typed deterministic calculation result."""

    calculation_id: str
    operation: str
    document_id: str = ""
    sheet_name: str | None = None
    row_count: int = 0
    is_complete: bool = True
    values: dict[str, Any] = Field(default_factory=dict)
    table_rows: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
