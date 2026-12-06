"""Validated adaptive response blocks, charts, and diagrams."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HeadingBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["heading"] = "heading"
    level: int = Field(default=2, ge=1, le=4)
    text: str = Field(..., min_length=1, max_length=200)


class ParagraphBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["paragraph"] = "paragraph"
    text: str = Field(..., min_length=1, max_length=8000)


class MetricBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["metric"] = "metric"
    label: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1, max_length=100)
    unit: str = Field(default="", max_length=40)
    source_ref: str = Field(default="", max_length=64)


class TableBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["table"] = "table"
    title: str = Field(default="", max_length=150)
    columns: list[str] = Field(..., min_length=1, max_length=30)
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    source_ref: str = Field(default="", max_length=64)


class ChartBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["chart"] = "chart"
    chart_type: Literal["bar", "line", "area", "scatter"] = "bar"
    title: str = Field(..., min_length=1, max_length=150)
    x_label: str = Field(default="", max_length=80)
    y_label: str = Field(default="", max_length=80)
    unit: str = Field(default="", max_length=40)
    data: list[dict[str, Any]] = Field(..., min_length=1, max_length=100)
    x_key: str = Field(..., min_length=1, max_length=64)
    y_key: str = Field(..., min_length=1, max_length=64)
    source_ref: str = Field(default="", max_length=64)

    @model_validator(mode="after")
    def _validate_finite_y(self) -> ChartBlock:
        for row in self.data:
            val = row.get(self.y_key)
            if isinstance(val, (int, float)) and not math.isfinite(float(val)):
                raise ValueError("Chart data contains non-finite numeric values.")
        return self


class DiagramNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(..., min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    label: str = Field(..., min_length=1, max_length=80)


class DiagramEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(..., min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    target: str = Field(..., min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    label: str = Field(default="", max_length=40)


class DiagramBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["diagram"] = "diagram"
    diagram_type: Literal["flowchart", "architecture", "timeline"] = "flowchart"
    title: str = Field(..., min_length=1, max_length=150)
    is_verified_source: bool = False
    nodes: list[DiagramNode] = Field(..., min_length=1, max_length=25)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=40)
    source_ref: str = Field(default="", max_length=64)

    def to_mermaid(self) -> str:
        """Deterministically render validated nodes and edges to Mermaid."""
        lines = ["flowchart TD"]
        for n in self.nodes:
            safe_label = n.label.replace('"', "'")
            lines.append(f'    {n.id}["{safe_label}"]')
        for e in self.edges:
            if e.label:
                safe_edge = e.label.replace('"', "'")
                lines.append(f'    {e.source} -->|"{safe_edge}"| {e.target}')
            else:
                lines.append(f"    {e.source} --> {e.target}")
        return "\n".join(lines)


class WarningBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["warning"] = "warning"
    text: str = Field(..., min_length=1, max_length=500)


ResponseBlock = Annotated[
    HeadingBlock
    | ParagraphBlock
    | MetricBlock
    | TableBlock
    | ChartBlock
    | DiagramBlock
    | WarningBlock,
    Field(discriminator="type"),
]
