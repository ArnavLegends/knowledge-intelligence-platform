"""XLSX extraction with bounded worksheet coverage and cached-formula disclosure."""

import io
from collections.abc import Iterator
from contextlib import closing

from openpyxl import load_workbook

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)
from app.services.documents.parsers.office import validate_office_archive

_MAX_ROWS_PER_SHEET = 2000
_MAX_COLS_PER_SHEET = 50
_MAX_TOTAL_ROW_SLOTS = 10_000
_MAX_SHEETS = 128


class XlsxParser(DocumentParser):
    name = "xlsx"
    extensions = (".xlsx", ".xls")
    media_types = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
    )

    def parse(self, filename: str, content: bytes) -> ParseResult:
        validate_office_archive(filename, content, self.name)
        truncated = False
        cached_formulas = uncached_formulas = invalid_cells = unknown_dimensions = 0
        sheets_examined = 0

        def parts(values_book, formula_book) -> Iterator[LocatedPart]:
            nonlocal truncated, cached_formulas, uncached_formulas, invalid_cells
            nonlocal sheets_examined, unknown_dimensions
            row_budget = _MAX_TOTAL_ROW_SLOTS
            for sheet in values_book.worksheets:
                if sheets_examined >= _MAX_SHEETS or row_budget == 0:
                    truncated = True
                    return
                sheets_examined += 1
                sheet_name = sheet.title
                row_limit = min(row_budget, _MAX_ROWS_PER_SHEET)
                unknown_dimensions += not (sheet.max_row and sheet.max_column)
                if (sheet.max_row or 0) > row_limit or (
                    sheet.max_column or 0
                ) > _MAX_COLS_PER_SHEET:
                    truncated = True
                # Probe one extra row and column when the package omits dimensions.
                rows = min(sheet.max_row, row_limit) if sheet.max_row else row_limit + 1
                columns = (
                    min(sheet.max_column, _MAX_COLS_PER_SHEET)
                    if sheet.max_column
                    else _MAX_COLS_PER_SHEET + 1
                )
                yield f"## Sheet: {sheet_name}", {"sheet": sheet_name}
                options = {"max_row": rows, "max_col": columns}
                value_rows = sheet.iter_rows(**options)
                formula_rows = formula_book[sheet_name].iter_rows(**options)
                for row_number, (values, formulas) in enumerate(
                    zip(value_rows, formula_rows, strict=True), start=1
                ):
                    if row_number > row_limit:
                        truncated |= any(cell.value is not None for cell in formulas)
                        break
                    row_budget -= 1
                    if columns > _MAX_COLS_PER_SHEET:
                        truncated |= formulas[_MAX_COLS_PER_SHEET].value is not None
                    cells = []
                    for value, formula in zip(
                        values[:_MAX_COLS_PER_SHEET],
                        formulas[:_MAX_COLS_PER_SHEET],
                        strict=True,
                    ):
                        if formula.data_type == "f":
                            cached_formulas += value.value is not None
                            uncached_formulas += value.value is None
                            if value.value is None:
                                cells.append("[formula cache missing]")
                                continue
                        invalid_cells += value.data_type == "e"
                        cells.append(
                            str(value.value) if value.value is not None else ""
                        )
                    while cells and not cells[-1]:
                        cells.pop()
                    if cells:
                        yield (
                            f"Row {row_number}: " + " | ".join(cells),
                            {
                                "sheet": sheet_name,
                                "row": row_number,
                            },
                        )

        try:
            with (
                closing(
                    load_workbook(io.BytesIO(content), read_only=True, data_only=True)
                ) as values,
                closing(
                    load_workbook(io.BytesIO(content), read_only=True, data_only=False)
                ) as formulas,
            ):
                sheet_names = values.sheetnames
                chart_sheets = len(values.chartsheets)
                text, spans, text_truncated = join_bounded_parts(
                    parts(values, formulas), "\n", limit=MAX_EXTRACTED_CHARS
                )
        except Exception:
            raise DocumentParseError(
                "Invalid or unreadable XLSX file. Open it in Excel and save a new "
                ".xlsx copy."
            ) from None
        row_count = sum("row" in locator for _, _, locator in spans)
        if not row_count:
            raise DocumentParseError("XLSX workbook contains no readable cell data.")
        truncated |= text_truncated
        warnings = ["Formula results use values cached by the spreadsheet application."]
        if uncached_formulas:
            warnings.append(
                "Some formulas have no cached value. Recalculate and save in Excel."
            )
        if invalid_cells:
            warnings.append("Some cells contain spreadsheet error values.")
        if chart_sheets:
            warnings.append("Chart sheets were not analyzed.")
        if unknown_dimensions:
            warnings.append(
                "Some worksheets lack dimensions. Extraction coverage is uncertain."
            )
        if truncated:
            warnings.append(
                "Workbook extraction was truncated by worksheet, row, column or text "
                "limits."
            )
        return ParseResult(
            text=text,
            source_spans=spans,
            media_type=self.media_types[0],
            metadata={
                "format": "xlsx",
                "sheets": ", ".join(sheet_names),
                "worksheet_count": len(sheet_names) - chart_sheets,
                "worksheets_examined": sheets_examined,
                "worksheets_without_dimensions": unknown_dimensions,
                "row_count": row_count,
                "formula_value_mode": "cached_only",
                "cached_formula_cells": cached_formulas,
                "uncached_formula_cells": uncached_formulas,
                "invalid_cells": invalid_cells,
                "truncated": int(truncated),
                "completeness": "partial"
                if truncated
                or uncached_formulas
                or invalid_cells
                or chart_sheets
                or unknown_dimensions
                else "complete",
                "warnings": " ".join(warnings),
            },
        )
