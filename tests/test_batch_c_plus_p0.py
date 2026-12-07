"""P0 tests for multi-format ingestion, structured analytics, and adaptive blocks."""

from __future__ import annotations

import io
import json

import openpyxl
import pytest
from pptx import Presentation
from pydantic import ValidationError

from app.core.exceptions import DocumentParseError
from app.services.agents.blocks import (
    ChartBlock,
    DiagramBlock,
    DiagramEdge,
    DiagramNode,
)
from app.services.analytics import (
    AggregateOp,
    FilterOp,
    FilterSpec,
    StructuredDataEngine,
)
from app.services.documents.parsers.registry import build_default_registry


def _make_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Region", "Revenue", "Units"])
    ws.append(["North", 100.0, 10])
    ws.append(["South", 200.0, 20])
    ws.append(["North", 150.0, 15])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_pptx_bytes() -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Q1 Review"
    slide.placeholders[1].text = "Revenue grew 15%."
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_multi_format_parsers_via_registry():
    reg = build_default_registry()

    csv_res = reg.select("data.csv").parse("data.csv", b"a,b\n1,2\n3,4\n")
    assert csv_res.metadata["format"] == "csv"
    assert csv_res.metadata["row_count"] == 2

    tsv_res = reg.select("data.tsv").parse("data.tsv", b"a\tb\n1\t2\n")
    assert tsv_res.metadata["format"] == "tsv"

    xlsx_res = reg.select("sales.xlsx").parse("sales.xlsx", _make_xlsx_bytes())
    assert xlsx_res.metadata["format"] == "xlsx"
    assert "Sales" in xlsx_res.metadata["sheets"]

    pptx_res = reg.select("deck.pptx").parse("deck.pptx", _make_pptx_bytes())
    assert pptx_res.metadata["format"] == "pptx"
    assert "Q1 Review" in pptx_res.text

    json_res = reg.select("cfg.json").parse(
        "cfg.json", json.dumps({"service": "kip", "v": 2}).encode()
    )
    assert json_res.metadata["format"] == "json"
    assert "$.service: kip" in json_res.text


def test_structured_data_engine_operations():
    engine = StructuredDataEngine()
    xlsx = _make_xlsx_bytes()

    insp = engine.inspect_dataset(xlsx, "sales.xlsx", document_id="doc_1")
    assert insp.row_count == 3
    assert insp.is_complete is True
    assert "Revenue" in insp.values["columns"]

    agg = engine.aggregate_data(xlsx, "sales.xlsx", "Revenue", AggregateOp.SUM)
    assert agg.values["result"] == 450.0

    grp = engine.group_by(xlsx, "sales.xlsx", "Region", "Revenue", AggregateOp.SUM)
    by_reg = {r["Region"]: r["sum_Revenue"] for r in grp.table_rows}
    assert by_reg["North"] == 250.0
    assert by_reg["South"] == 200.0

    flt = engine.filter_records(
        xlsx,
        "sales.xlsx",
        [FilterSpec(column="Region", op=FilterOp.EQ, value="South")],
    )
    assert flt.row_count == 1
    assert flt.table_rows[0]["Revenue"] == 200.0

    corr = engine.correlation_analysis(xlsx, "sales.xlsx", "Revenue", "Units")
    assert corr.values["pearson_r"] == 1.0

    with pytest.raises(DocumentParseError):
        engine.aggregate_data(xlsx, "sales.xlsx", "MissingCol", AggregateOp.SUM)


def test_chart_and_diagram_block_validation():
    chart = ChartBlock(
        title="Revenue by Region",
        x_key="Region",
        y_key="Revenue",
        data=[{"Region": "North", "Revenue": 250.0}],
    )
    assert chart.chart_type == "bar"

    with pytest.raises(ValidationError):
        ChartBlock(
            title="Bad Chart",
            x_key="x",
            y_key="y",
            data=[{"x": "a", "y": float("nan")}],
        )

    diag = DiagramBlock(
        title="Ingestion Flow",
        is_verified_source=True,
        nodes=[
            DiagramNode(id="A", label="Upload"),
            DiagramNode(id="B", label="Parse"),
        ],
        edges=[DiagramEdge(source="A", target="B", label="validate")],
    )
    mermaid = diag.to_mermaid()
    assert 'A["Upload"]' in mermaid
    assert 'A -->|"validate"| B' in mermaid
