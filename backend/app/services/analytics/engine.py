"""Deterministic, read-only pandas/openpyxl analytics engine."""

from __future__ import annotations

import io
import math
import uuid
from typing import Any

import pandas as pd

from app.core.exceptions import DocumentParseError
from app.services.analytics.models import (
    AggregateOp,
    AnalyticsRequest,
    AnalyticsResult,
    FilterOp,
    FilterSpec,
)

_MAX_ANALYTICS_ROWS = 20000
_MAX_OUTPUT_ROWS = 100


def _page(df: pd.DataFrame, offset: int, limit: int) -> list[dict[str, Any]]:
    return [
        {str(k): _clean_val(v) for k, v in row.items()}
        for row in df.iloc[offset : offset + min(limit, _MAX_OUTPUT_ROWS)].to_dict(
            orient="records"
        )
    ]


def _clean_val(val: Any) -> Any:
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)) and not math.isfinite(float(val)):
        return None
    if hasattr(val, "item"):
        return val.item()
    return val


class StructuredDataEngine:
    """Executes allowlisted, deterministic read-only operations on tabular data."""

    def run(
        self, payload: AnalyticsRequest, raw: bytes, filename: str
    ) -> AnalyticsResult:
        source = {"document_id": payload.document_id, "sheet_name": payload.sheet_name}
        page = {"offset": payload.offset, "limit": payload.limit}
        match payload.operation:
            case "inspect":
                return self.inspect_dataset(raw, filename, **source, **page)
            case "describe":
                return self.describe_dataset(raw, filename, **source)
            case "filter":
                return self.filter_records(
                    raw, filename, payload.filters, **source, **page
                )
            case "period_comparison":
                if not payload.group_col or not payload.value_col:
                    raise DocumentParseError(
                        "Choose a period column and a value column."
                    )
                return self.period_comparison(
                    raw,
                    filename,
                    payload.group_col,
                    payload.value_col,
                    **source,
                    **page,
                )
            case "group_by":
                if not payload.group_col or not payload.value_col:
                    raise DocumentParseError(
                        "Choose a grouping column and value column."
                    )
                return self.group_by(
                    raw,
                    filename,
                    payload.group_col,
                    payload.value_col,
                    payload.op,
                    limit=payload.limit,
                    **source,
                )
            case "aggregate":
                if not payload.column:
                    raise DocumentParseError("Choose a numeric column to aggregate.")
                return self.aggregate_data(
                    raw, filename, payload.column, payload.op, **source
                )
            case "correlation":
                if (
                    not payload.column
                    or not payload.col_b
                    or payload.column == payload.col_b
                ):
                    raise DocumentParseError("Choose two distinct numeric columns.")
                return self.correlation_analysis(
                    raw, filename, payload.column, payload.col_b, **source
                )

    def load_dataframe(
        self, raw_bytes: bytes, filename: str, sheet_name: str | None = None
    ) -> tuple[pd.DataFrame, bool, list[str]]:
        lower = filename.lower()
        warnings: list[str] = []
        try:
            if lower.endswith(".csv"):
                df = pd.read_csv(io.BytesIO(raw_bytes), nrows=_MAX_ANALYTICS_ROWS + 1)
            elif lower.endswith(".tsv"):
                df = pd.read_csv(
                    io.BytesIO(raw_bytes), sep="\t", nrows=_MAX_ANALYTICS_ROWS + 1
                )
            elif lower.endswith(".xlsx"):
                df = pd.read_excel(
                    io.BytesIO(raw_bytes),
                    sheet_name=sheet_name or 0,
                    engine="openpyxl",
                    nrows=_MAX_ANALYTICS_ROWS + 1,
                )
                warnings.append(
                    "Workbook data uses cached cell values. Formulas stay as saved."
                )
            else:
                raise DocumentParseError(
                    f"Structured analytics not supported for '{filename}'."
                )
        except DocumentParseError:
            raise
        except Exception as exc:
            raise DocumentParseError(
                "Could not read this dataset. Check the file and worksheet name."
            ) from exc

        is_complete = len(df) <= _MAX_ANALYTICS_ROWS
        if not is_complete:
            df = df.iloc[:_MAX_ANALYTICS_ROWS]
            warnings.append(
                f"Dataset truncated to {_MAX_ANALYTICS_ROWS} rows for safety."
            )
        return df, is_complete, warnings

    def inspect_dataset(
        self,
        raw_bytes: bytes,
        filename: str,
        document_id: str = "",
        sheet_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        schema = {str(col): str(dtype) for col, dtype in df.dtypes.items()}
        missing = {str(col): int(df[col].isna().sum()) for col in df.columns}
        sheets = []
        if filename.lower().endswith(".xlsx"):
            with pd.ExcelFile(io.BytesIO(raw_bytes), engine="openpyxl") as book:
                sheets = book.sheet_names
                sheet_name = sheet_name or (sheets[0] if sheets else None)
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="inspect_dataset",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            values={
                "columns": list(schema.keys()),
                "dtypes": schema,
                "missing": missing,
                "sheets": sheets,
            },
            row_scope={"offset": offset, "limit": limit, "analyzed_rows": len(df)},
            table_rows=_page(df, offset, limit),
            warnings=warnings,
        )

    def describe_dataset(
        self,
        raw_bytes: bytes,
        filename: str,
        document_id: str = "",
        sheet_name: str | None = None,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        num_df = df.select_dtypes(include="number")
        stats: dict[str, dict[str, Any]] = {}
        for col in num_df.columns:
            s = num_df[col].dropna()
            if len(s) == 0:
                continue
            stats[str(col)] = {
                "count": int(len(s)),
                "mean": _clean_val(round(float(s.mean()), 4)),
                "min": _clean_val(float(s.min())),
                "max": _clean_val(float(s.max())),
                "sum": _clean_val(round(float(s.sum()), 4)),
                "median": _clean_val(float(s.median())),
                "std": _clean_val(float(s.std())),
                "missing": int(df[col].isna().sum()),
            }
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="describe_dataset",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            values={"numeric_summary": stats},
            warnings=warnings,
        )

    def filter_records(
        self,
        raw_bytes: bytes,
        filename: str,
        filters: list[FilterSpec],
        columns: list[str] | None = None,
        limit: int = 50,
        document_id: str = "",
        sheet_name: str | None = None,
        offset: int = 0,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        for f in filters:
            if f.column not in df.columns:
                raise DocumentParseError(f"Unknown column '{f.column}'.")
            col = df[f.column]
            if f.op == FilterOp.EQ:
                df = df[col == f.value]
            elif f.op == FilterOp.NE:
                df = df[col != f.value]
            elif f.op == FilterOp.GT:
                df = df[col > f.value]
            elif f.op == FilterOp.GTE:
                df = df[col >= f.value]
            elif f.op == FilterOp.LT:
                df = df[col < f.value]
            elif f.op == FilterOp.LTE:
                df = df[col <= f.value]
            elif f.op == FilterOp.CONTAINS:
                df = df[
                    col.astype("string").str.contains(
                        str(f.value), case=False, na=False, regex=False
                    )
                ]

        if columns:
            missing_cols = [c for c in columns if c not in df.columns]
            if missing_cols:
                raise DocumentParseError(f"Unknown columns: {missing_cols}")
            df = df[columns]

        rows = _page(df, offset, limit)
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="filter_records",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            row_scope={"offset": offset, "limit": limit, "matched_rows": len(df)},
            filters=filters,
            table_rows=rows,
            warnings=warnings,
        )

    def aggregate_data(
        self,
        raw_bytes: bytes,
        filename: str,
        column: str,
        op: AggregateOp,
        document_id: str = "",
        sheet_name: str | None = None,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        if column not in df.columns:
            raise DocumentParseError(f"Unknown column '{column}'.")
        series = (
            pd.to_numeric(df[column], errors="coerce")
            .replace([math.inf, -math.inf], math.nan)
            .dropna()
        )
        if len(series) != len(df):
            warnings.append(
                f"Excluded {len(df) - len(series)} rows with "
                "missing or invalid numeric values."
            )
            is_complete = False
        if len(series) == 0:
            return AnalyticsResult(
                calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
                operation=f"aggregate_{op.value}",
                document_id=document_id,
                sheet_name=sheet_name,
                row_count=len(df),
                is_complete=is_complete,
                values={"column": column, "op": op.value, "result": None},
                warnings=warnings + [f"No valid numeric values in '{column}'."],
            )
        val_map = {
            AggregateOp.SUM: float(series.sum()),
            AggregateOp.MEAN: float(series.mean()),
            AggregateOp.MEDIAN: float(series.median()),
            AggregateOp.MIN: float(series.min()),
            AggregateOp.MAX: float(series.max()),
            AggregateOp.COUNT: int(len(series)),
        }
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation=f"aggregate_{op.value}",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            row_scope={"analyzed_rows": len(series), "available_rows": len(df)},
            values={
                "column": column,
                "op": op.value,
                "result": _clean_val(round(val_map[op], 4))
                if op != AggregateOp.COUNT
                else val_map[op],
            },
            warnings=warnings,
        )

    def group_by(
        self,
        raw_bytes: bytes,
        filename: str,
        group_col: str,
        value_col: str,
        op: AggregateOp,
        limit: int = 50,
        document_id: str = "",
        sheet_name: str | None = None,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        for c in (group_col, value_col):
            if c not in df.columns:
                raise DocumentParseError(f"Unknown column '{c}'.")
        df = df.copy()
        df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
        grouped = (
            df.groupby(group_col, dropna=False)[value_col].agg(op.value).reset_index()
        )
        rows = [
            {
                str(group_col): _clean_val(r[group_col]),
                f"{op.value}_{value_col}": _clean_val(
                    round(float(r[value_col]), 4)
                    if pd.notna(r[value_col]) and op != AggregateOp.COUNT
                    else r[value_col]
                ),
            }
            for r in grouped.head(min(limit, _MAX_OUTPUT_ROWS)).to_dict(
                orient="records"
            )
        ]
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation=f"group_by_{op.value}",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            table_rows=rows,
            warnings=warnings,
        )

    def correlation_analysis(
        self,
        raw_bytes: bytes,
        filename: str,
        col_a: str,
        col_b: str,
        document_id: str = "",
        sheet_name: str | None = None,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        for c in (col_a, col_b):
            if c not in df.columns:
                raise DocumentParseError(f"Unknown column '{c}'.")
        sub = df[[col_a, col_b]].apply(pd.to_numeric, errors="coerce").dropna()
        if len(sub) < 2:
            return AnalyticsResult(
                calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
                operation="correlation_analysis",
                document_id=document_id,
                sheet_name=sheet_name,
                row_count=len(df),
                is_complete=is_complete,
                values={"col_a": col_a, "col_b": col_b, "pearson_r": None},
                warnings=warnings
                + ["Insufficient paired numeric rows for correlation."],
            )
        r = _clean_val(round(float(sub[col_a].corr(sub[col_b])), 4))
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="correlation_analysis",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
            values={"col_a": col_a, "col_b": col_b, "pearson_r": r, "n": len(sub)},
            warnings=warnings,
        )

    def period_comparison(
        self,
        raw_bytes: bytes,
        filename: str,
        period_col: str,
        value_col: str,
        document_id: str = "",
        sheet_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> AnalyticsResult:
        frame, complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        if period_col == value_col or not {period_col, value_col}.issubset(
            frame.columns
        ):
            raise DocumentParseError(
                "Choose distinct period and numeric value columns."
            )
        raw_values = pd.to_numeric(frame[value_col], errors="coerce").replace(
            [math.inf, -math.inf], math.nan
        )
        valid = raw_values.notna() & frame[period_col].notna()
        if not valid.all():
            warnings.append(
                f"{int((~valid).sum())} rows have missing periods or invalid values."
            )
            complete = False
        periods = frame[period_col].astype("string")
        if periods[valid].duplicated().any():
            raise DocumentParseError(
                "Period labels must be unique. Group the values by period first."
            )
        values = raw_values.where(valid)
        previous = values.shift(1)
        changes = ((values - previous) / previous.where(previous != 0) * 100).round(2)
        if (previous == 0).any():
            warnings.append("Percentage change is unavailable after a zero baseline.")
            complete = False
        series = pd.DataFrame(
            {"period": periods, "value": values, "change_percent": changes}
        )
        first = values.iloc[0] if len(values) else math.nan
        last = values.iloc[-1] if len(values) else math.nan
        overall = (
            _clean_val(round(float((last - first) / first * 100), 2))
            if first and pd.notna(first)
            else None
        )
        highest = str(periods.loc[values.idxmax()]) if values.notna().any() else None
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="period_comparison",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(series),
            row_scope={
                "offset": offset,
                "limit": limit,
                "analyzed_rows": int(valid.sum()),
                "order": "source",
            },
            is_complete=complete,
            values={
                "growth_percent": overall,
                "highest_period": highest,
                "period_column": period_col,
                "value_column": value_col,
            },
            table_rows=_page(series, offset, limit),
            warnings=warnings,
        )
