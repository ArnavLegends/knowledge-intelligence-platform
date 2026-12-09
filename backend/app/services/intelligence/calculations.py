"""Resolve straightforward chat calculations using validated dataset operations."""

import re

from app.services.analytics.models import AggregateOp, AnalyticsRequest, AnalyticsResult
from app.services.analytics.service import run_retained_analytics
from app.services.documents.jobs import get_ingestion_jobs

_OPERATIONS = (
    (r"distinct count|unique (?:count|values)", AggregateOp.DISTINCT_COUNT),
    (r"average|mean", AggregateOp.MEAN),
    (r"median", AggregateOp.MEDIAN),
    (r"variance", AggregateOp.VARIANCE),
    (r"standard deviation", AggregateOp.STD),
    (r"percentile", AggregateOp.PERCENTILE),
    (r"minimum|min", AggregateOp.MIN),
    (r"maximum|max", AggregateOp.MAX),
    (r"sum|total", AggregateOp.SUM),
    (r"count", AggregateOp.COUNT),
)


def calculate(
    question: str, workspace_id: str, scope: list[str] | None
) -> tuple[AnalyticsResult | None, str]:
    datasets = get_ingestion_jobs().datasets(workspace_id, 200, 0)
    if scope is not None:
        datasets = [dataset for dataset in datasets if dataset["document_id"] in scope]
    named = [
        dataset
        for dataset in datasets
        if dataset["filename"].casefold() in question.casefold()
    ]
    eligible = named or datasets
    if len(eligible) != 1:
        return (
            None,
            "Choose one ready CSV, TSV, or Excel dataset to run the calculation.",
        )
    if re.search(
        r"\b(?:where|filtered|excluding|group by|per month)\b", question, re.I
    ):
        return (
            None,
            "Use Data Intelligence to choose filters or groups for this calculation.",
        )
    doc_id = eligible[0]["document_id"]
    selection = next(
        (
            op
            for pattern, op in _OPERATIONS
            if re.search(rf"\b(?:{pattern})\b", question, re.I)
        ),
        None,
    )
    if selection is None:
        return (
            None,
            "Specify the calculation and column, or use Data Intelligence.",
        )
    preview = run_retained_analytics(
        AnalyticsRequest(document_id=doc_id, operation="inspect", limit=1),
        workspace_id,
    )
    columns = sorted(preview.values["columns"], key=len, reverse=True)
    mentioned = [
        column
        for column in columns
        if re.search(r"(?<!\w)" + re.escape(column) + r"(?!\w)", question, re.I)
    ]
    if len(mentioned) != 1:
        return None, "Specify one dataset column for this calculation."
    percentile = 50.0
    if selection == AggregateOp.PERCENTILE:
        match = re.search(
            r"\b(\d{1,3}(?:\.\d+)?)(?:st|nd|rd|th)?\s+percentile", question, re.I
        )
        if not match or float(match[1]) > 100:
            return None, "Specify a percentile from 0 through 100."
        percentile = float(match[1])
    result = run_retained_analytics(
        AnalyticsRequest(
            document_id=doc_id,
            operation="aggregate",
            op=selection,
            column=mentioned[0],
            percentile=percentile,
        ),
        workspace_id,
    )
    label = {
        AggregateOp.MEAN: "Mean",
        AggregateOp.STD: "Standard deviation",
        AggregateOp.VARIANCE: "Variance",
        AggregateOp.PERCENTILE: f"{percentile:g} percentile",
        AggregateOp.DISTINCT_COUNT: "Distinct count",
    }.get(selection, selection.value.title())
    value = result.values["result"]
    analyzed_rows = result.row_scope.get("analyzed_rows", result.row_count)
    answer = (
        f"{label} of **{mentioned[0]}** in **{eligible[0]['filename']}** is "
        f"**{value if value is not None else 'unavailable'}**. "
        f"The calculation analyzed {analyzed_rows} rows."
    )
    if result.warnings:
        answer += "\n\n" + "\n".join(f"- {warning}" for warning in result.warnings)
    return result, answer
