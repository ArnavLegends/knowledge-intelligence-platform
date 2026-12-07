"""XLSX spreadsheet parser using read-only, data-only openpyxl."""

from __future__ import annotations

import io

import openpyxl

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    DocumentParser,
    ParseResult,
    join_located_parts,
)

_MAX_ROWS_PER_SHEET = 2000
_MAX_COLS_PER_SHEET = 50


class XlsxParser(DocumentParser):
    """Parses XLSX workbooks without executing macros or formulas."""

    name = "xlsx"
    extensions = (".xlsx",)
    media_types = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",)

    def parse(self, filename: str, content: bytes) -> ParseResult:
        try:
            wb = openpyxl.load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception as exc:
            raise DocumentParseError(f"Invalid or unreadable XLSX file: {exc}") from exc

        try:
            sections: list[tuple[str, dict[str, str | int]]] = []
            sheet_names = list(wb.sheetnames)
            total_rows = 0
            for sheet_name in sheet_names:
                ws = wb[sheet_name]
                sections.append((f"## Sheet: {sheet_name}", {"sheet": sheet_name}))
                for r_idx, row in enumerate(
                    ws.iter_rows(
                        max_row=_MAX_ROWS_PER_SHEET,
                        max_col=_MAX_COLS_PER_SHEET,
                        values_only=True,
                    ),
                    start=1,
                ):
                    if all(v is None for v in row):
                        continue
                    total_rows += 1
                    vals = [str(v) if v is not None else "" for v in row]
                    sections.append(
                        (
                            f"Row {r_idx}: " + " | ".join(vals),
                            {"sheet": sheet_name, "row": r_idx},
                        )
                    )
            if total_rows == 0:
                raise DocumentParseError(
                    "XLSX workbook contains no readable cell data."
                )
            text, spans = join_located_parts(sections, "\n")
            return ParseResult(
                text=text,
                source_spans=spans,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                metadata={
                    "format": "xlsx",
                    "sheets": ", ".join(sheet_names),
                    "row_count": total_rows,
                },
            )
        finally:
            wb.close()
