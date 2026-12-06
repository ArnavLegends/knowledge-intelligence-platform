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
    AnalyticsResult,
    FilterOp,
    FilterSpec,
)

_MAX_ANALYTICS_ROWS = 20000
_MAX_OUTPUT_ROWS = 100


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
            else:
                raise DocumentParseError(
                    f"Structured analytics not supported for '{filename}'."
                )
        except DocumentParseError:
            raise
        except Exception as exc:
            raise DocumentParseError(f"Failed to load tabular dataset: {exc}") from exc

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
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        schema = {str(col): str(dtype) for col, dtype in df.dtypes.items()}
        missing = {str(col): int(df[col].isna().sum()) for col in df.columns}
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
            },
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
                    col.astype(str).str.contains(str(f.value), case=False, na=False)
                ]

        if columns:
            missing_cols = [c for c in columns if c not in df.columns]
            if missing_cols:
                raise DocumentParseError(f"Unknown columns: {missing_cols}")
            df = df[columns]

        capped = min(limit, _MAX_OUTPUT_ROWS)
        rows = [
            {str(k): _clean_val(v) for k, v in row.items()}
            for row in df.head(capped).to_dict(orient="records")
        ]
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation="filter_records",
            document_id=document_id,
            sheet_name=sheet_name,
            row_count=len(df),
            is_complete=is_complete,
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
        series = pd.to_numeric(df[column], errors="coerce").dropna()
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
