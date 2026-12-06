"""Deterministic structured-data analytics engine for CSV, TSV, and XLSX."""

from app.services.analytics.engine import StructuredDataEngine
from app.services.analytics.models import (
    AggregateOp,
    AnalyticsResult,
    FilterOp,
    FilterSpec,
)

__all__ = [
    "AggregateOp",
    "AnalyticsResult",
    "FilterOp",
    "FilterSpec",
    "StructuredDataEngine",
]
