"""CSV and TSV document parser with bounded row/column limits."""

from __future__ import annotations

import csv
import io

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    DocumentParser,
    ParseResult,
    join_located_parts,
)

_MAX_ROWS = 5000
_MAX_COLS = 100


class CsvTsvParser(DocumentParser):
    """Parses CSV and TSV files into bounded text with column/row metadata."""

    name = "csv_tsv"
    extensions = (".csv", ".tsv")
    media_types = ("text/csv", "text/tab-separated-values")

    def parse(self, filename: str, content: bytes) -> ParseResult:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DocumentParseError("CSV/TSV file must be valid UTF-8.") from exc

        delimiter = "\t" if filename.lower().endswith(".tsv") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows: list[list[str]] = []
        for idx, row in enumerate(reader):
            if idx >= _MAX_ROWS + 1:
                break
            rows.append(row[:_MAX_COLS])

        if not rows:
            raise DocumentParseError("CSV/TSV file is empty.")

        headers = rows[0]
        data_rows = rows[1:]
        lines = [(f"Columns ({len(headers)}): {', '.join(headers)}", {})]
        for r_idx, row in enumerate(data_rows, start=1):
            pairs = [
                f"{headers[c] if c < len(headers) else f'col_{c}'}={val}"
                for c, val in enumerate(row)
            ]
            lines.append((f"Row {r_idx}: " + " | ".join(pairs), {"row": r_idx}))

        normalized, spans = join_located_parts(lines, "\n")
        return ParseResult(
            text=normalized,
            source_spans=spans,
            media_type="text/tab-separated-values" if delimiter == "\t" else "text/csv",
            metadata={
                "format": "tsv" if delimiter == "\t" else "csv",
                "columns": ", ".join(headers),
                "row_count": len(data_rows),
                "truncated": int(len(rows) > _MAX_ROWS),
            },
        )
