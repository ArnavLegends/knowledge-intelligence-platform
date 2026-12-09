"""Deterministic, read-only pandas/openpyxl analytics engine."""

from __future__ import annotations

import io
import math
import uuid
from typing import Any, BinaryIO

import pandas as pd

from app.core.exceptions import DocumentParseError
from app.services.analytics.cache import DatasetKey, dataset_cache
from app.services.analytics.models import (
    AggregateOp,
    AnalyticsRequest,
    AnalyticsResult,
    FilterOp,
    FilterSpec,
)
from app.services.documents.parsers.csv_tsv import detect_delimited_layout

_MAX_ANALYTICS_ROWS = 20000
_MAX_ANALYTICS_COLUMNS = 256
_MAX_OUTPUT_ROWS = 100
DataSource = bytes | BinaryIO


def _reader(raw: DataSource) -> BinaryIO:
    if isinstance(raw, bytes):
        return io.BytesIO(raw)
    raw.seek(0)
    return raw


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

    def __init__(self, cache_key: DatasetKey | None = None) -> None:
        self._cache_key = cache_key

    def run(
        self, payload: AnalyticsRequest, raw: DataSource, filename: str
    ) -> AnalyticsResult:
        source = {"document_id": payload.document_id, "sheet_name": payload.sheet_name}
        page = {"offset": payload.offset, "limit": payload.limit}
        match payload.operation:
            case "inspect":
                return self.inspect_dataset(raw, filename, **source, **page)
            case "describe":
                return self.describe_dataset(raw, filename, **source)
            case "top_n" | "duplicates" | "quality":
                return self.quality_and_order(payload, raw, filename)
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
                    percentile=payload.percentile,
                    **source,
                )
            case "aggregate":
                if not payload.column:
                    raise DocumentParseError("Choose a numeric column to aggregate.")
                return self.aggregate_data(
                    raw,
                    filename,
                    payload.column,
                    payload.op,
                    percentile=payload.percentile,
                    **source,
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
        self, raw_bytes: DataSource, filename: str, sheet_name: str | None = None
    ) -> tuple[pd.DataFrame, bool, list[str]]:
        key = (
            (self._cache_key, sheet_name, _MAX_ANALYTICS_ROWS, _MAX_ANALYTICS_COLUMNS)
            if self._cache_key
            else None
        )
        cached = dataset_cache.get(key) if key else None
        if cached is not None:
            frame, complete, warnings = cached
            return frame, complete, list(warnings)
        frame, complete, warnings = self._parse_dataframe(
            raw_bytes, filename, sheet_name
        )
        if key:
            dataset_cache.put(key, (frame, complete, tuple(warnings)))
        return frame, complete, warnings

    def _parse_dataframe(
        self, raw_bytes: DataSource, filename: str, sheet_name: str | None
    ) -> tuple[pd.DataFrame, bool, list[str]]:
        lower = filename.lower()
        warnings: list[str] = []
        columns_complete = True
        try:
            if lower.endswith((".csv", ".tsv")):
                encoding, separator = detect_delimited_layout(
                    _reader(raw_bytes).read(8192),
                    filename,
                )
                reader_options = dict(encoding=encoding, sep=separator)
                columns = pd.read_csv(
                    _reader(raw_bytes), nrows=0, **reader_options
                ).columns
                if len(columns) > _MAX_ANALYTICS_COLUMNS:
                    columns_complete = False
                    warnings.append(
                        f"Analyzed the first {_MAX_ANALYTICS_COLUMNS} columns."
                    )
                df = pd.read_csv(
                    _reader(raw_bytes),
                    nrows=_MAX_ANALYTICS_ROWS + 1,
                    usecols=list(columns[:_MAX_ANALYTICS_COLUMNS]),
                    **reader_options,
                )
            elif lower.endswith(".xlsx"):
                with pd.ExcelFile(_reader(raw_bytes), engine="openpyxl") as workbook:
                    sheet = workbook.book[sheet_name or workbook.sheet_names[0]]
                    if sheet.max_column and sheet.max_column > _MAX_ANALYTICS_COLUMNS:
                        raise DocumentParseError(
                            f"This worksheet exceeds {_MAX_ANALYTICS_COLUMNS} columns."
                        )
                    df = workbook.parse(
                        sheet_name=sheet_name or 0, nrows=_MAX_ANALYTICS_ROWS + 1
                    )
                warnings.append(
                    "Workbook data uses cached cell values. Formulas stay as saved."
                )
            else:
                raise DocumentParseError(
                    "Structured analytics supports CSV, TSV and XLSX sources."
                )
        except DocumentParseError:
            raise
        except Exception as exc:
            raise DocumentParseError(
                "Could not read this dataset. Check the file and worksheet name."
            ) from exc

        rows_complete = len(df) <= _MAX_ANALYTICS_ROWS
        if not rows_complete:
            df = df.iloc[:_MAX_ANALYTICS_ROWS]
            warnings.append(
                f"Dataset truncated to {_MAX_ANALYTICS_ROWS} rows for safety."
            )
        return df, rows_complete and columns_complete, warnings

    def quality_and_order(
        self, payload: AnalyticsRequest, raw: DataSource, filename: str
    ) -> AnalyticsResult:
        frame, complete, warnings = self.load_dataframe(
            raw, filename, payload.sheet_name
        )
        total = len(frame)
        scope = {
            "available_rows": total,
            "offset": payload.offset,
            "limit": payload.limit,
        }
        values = {}
        rows = []
        if payload.operation == "quality":
            values = {
                "missing_by_column": {
                    str(key): int(value) for key, value in frame.isna().sum().items()
                },
                "distinct_by_column": {
                    str(key): int(value) for key, value in frame.nunique().items()
                },
                "excess_duplicate_rows": int(frame.duplicated().sum()),
                "all_missing_rows": int(frame.isna().all(axis=1).sum()),
            }
        else:
            if payload.operation == "duplicates":
                frame = frame[frame.duplicated(keep=False)]
            else:
                if payload.column not in frame.columns:
                    raise DocumentParseError("Choose an available column to sort.")
                try:
                    frame = frame.sort_values(
                        payload.column, ascending=not payload.descending, kind="stable"
                    )
                except TypeError as exc:
                    raise DocumentParseError(
                        "The selected column mixes incompatible value types."
                    ) from exc
                values = {"column": payload.column, "descending": payload.descending}
            rows = _page(frame, payload.offset, payload.limit)
            scope.update(matched_rows=len(frame), returned_rows=len(rows))
        return AnalyticsResult(
            calculation_id=f"calc_{uuid.uuid4().hex[:8]}",
            operation=payload.operation,
            document_id=payload.document_id,
            sheet_name=payload.sheet_name,
            row_count=len(frame),
            is_complete=complete,
            row_scope=scope,
            values=values,
            table_rows=rows,
            warnings=warnings,
        )

    def inspect_dataset(
        self,
        raw_bytes: DataSource,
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
            with pd.ExcelFile(_reader(raw_bytes), engine="openpyxl") as book:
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
        raw_bytes: DataSource,
        filename: str,
        document_id: str = "",
        sheet_name: str | None = None,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        num_df = df.select_dtypes(include="number")
        stats: dict[str, dict[str, Any]] = {}
        for col in num_df.columns:
            s = num_df[col].replace([math.inf, -math.inf], math.nan).dropna()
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
                "variance": _clean_val(float(s.var())),
                "distinct": int(s.nunique()),
                "p25": _clean_val(float(s.quantile(0.25))),
                "p75": _clean_val(float(s.quantile(0.75))),
                "missing": int(df[col].isna().sum()),
                "excluded": len(df) - len(s),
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
        raw_bytes: DataSource,
        filename: str,
        filters: list[FilterSpec],
        columns: list[str] | None = None,
        limit: int = 50,
        document_id: str = "",
        sheet_name: str | None = None,
        offset: int = 0,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        source_rows = len(df)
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
            row_scope={
                "offset": offset,
                "limit": limit,
                "matched_rows": len(df),
                "available_rows": source_rows,
                "excluded_rows": source_rows - len(df),
            },
            filters=filters,
            table_rows=rows,
            warnings=warnings,
        )

    def aggregate_data(
        self,
        raw_bytes: DataSource,
        filename: str,
        column: str,
        op: AggregateOp,
        document_id: str = "",
        sheet_name: str | None = None,
        *,
        percentile: float = 50,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        if column not in df.columns:
            raise DocumentParseError(f"Unknown column '{column}'.")
        series = (
            pd.to_numeric(df[column], errors="coerce")
            .replace([math.inf, -math.inf], math.nan)
            .dropna()
        )
        if op in (AggregateOp.COUNT, AggregateOp.DISTINCT_COUNT):
            series = df[column].dropna()
        if len(series) != len(df):
            warnings.append(
                f"Excluded {len(df) - len(series)} rows with missing or invalid values."
            )
            is_complete = False
        if len(series) == 0 and op not in (
            AggregateOp.COUNT,
            AggregateOp.DISTINCT_COUNT,
        ):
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
        if op == AggregateOp.PERCENTILE:
            value = _clean_val(round(float(series.quantile(percentile / 100)), 4))
        elif op == AggregateOp.DISTINCT_COUNT:
            value = int(series.nunique())
        elif op == AggregateOp.COUNT:
            value = int(len(series))
        else:
            value = _clean_val(round(float(series.agg(op.value)), 4))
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
                "result": value,
                **({"percentile": percentile} if op == AggregateOp.PERCENTILE else {}),
            },
            warnings=warnings,
        )

    def group_by(
        self,
        raw_bytes: DataSource,
        filename: str,
        group_col: str,
        value_col: str,
        op: AggregateOp,
        limit: int = 50,
        document_id: str = "",
        sheet_name: str | None = None,
        *,
        percentile: float = 50,
    ) -> AnalyticsResult:
        df, is_complete, warnings = self.load_dataframe(raw_bytes, filename, sheet_name)
        if group_col == value_col:
            raise DocumentParseError("Choose distinct grouping and value columns.")
        for c in (group_col, value_col):
            if c not in df.columns:
                raise DocumentParseError(f"Unknown column '{c}'.")
        df = df.copy()
        count_op = op in (AggregateOp.COUNT, AggregateOp.DISTINCT_COUNT)
        if not count_op:
            df[value_col] = pd.to_numeric(df[value_col], errors="coerce").replace(
                [math.inf, -math.inf], math.nan
            )
        missing = int(df[value_col].isna().sum())
        if missing:
            warnings.append(
                f"{missing} values were missing or unsuitable for this aggregation."
            )
        groups = df.groupby(group_col, dropna=False)[value_col]
        if op == AggregateOp.PERCENTILE:
            grouped = groups.quantile(percentile / 100).reset_index()
        else:
            grouped = groups.agg(
                "nunique" if op == AggregateOp.DISTINCT_COUNT else op.value
            ).reset_index()
        rows = [
            {
                str(group_col): _clean_val(r[group_col]),
                f"{op.value}_{value_col}": _clean_val(
                    round(float(r[value_col]), 4)
                    if pd.notna(r[value_col]) and not count_op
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
            row_scope={
                "groups": len(grouped),
                "returned_groups": len(rows),
                "excluded_values": missing,
            },
            table_rows=rows,
            warnings=warnings,
        )

    def correlation_analysis(
        self,
        raw_bytes: DataSource,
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
        sub = (
            df[[col_a, col_b]]
            .apply(pd.to_numeric, errors="coerce")
            .replace([math.inf, -math.inf], math.nan)
            .dropna()
        )
        warnings.append(
            "Correlation measures association and cannot establish causation."
        )
        excluded = len(df) - len(sub)
        if excluded:
            warnings.append(
                f"Excluded {excluded} rows without a valid pair of numeric values."
            )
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
            row_scope={"analyzed_rows": len(sub), "excluded_rows": excluded},
            values={"col_a": col_a, "col_b": col_b, "pearson_r": r, "n": len(sub)},
            warnings=warnings,
        )

    def period_comparison(
        self,
        raw_bytes: DataSource,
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
