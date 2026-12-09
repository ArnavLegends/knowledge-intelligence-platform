"""Streaming CSV/TSV extraction with bounded delimiter detection and diagnostics."""

import codecs
import csv
import io
from collections.abc import Iterator
from itertools import islice
from typing import BinaryIO

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)

_MAX_ROWS = 5000
_MAX_COLS = 100
_DELIMITER_SAMPLE = 8192


def _encoding(content: bytes) -> str:
    if content.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return "utf-32"
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    return "utf-8-sig"


def _detect_delimiter(sample: str, preferred: str) -> str:
    scores = {}
    for candidate in (",", "\t", ";", "|"):
        try:
            reader = csv.reader(io.StringIO(sample, newline=""), delimiter=candidate)
            widths = [len(row) for row in islice(reader, 32) if row]
        except csv.Error:
            continue
        if widths and widths[0] > 1:
            consistency = widths.count(widths[0]) / len(widths)
            scores[candidate] = (consistency, candidate == preferred, widths[0])
    return max(scores, key=scores.get) if scores else preferred


def detect_delimited_layout(sample: bytes, filename: str) -> tuple[str, str]:
    """Identify encoding and delimiter from a prefix of a delimited dataset."""
    encoding = _encoding(sample)
    preferred = "\t" if filename.lower().endswith(".tsv") else ","
    try:
        decoded = codecs.getincrementaldecoder(encoding)().decode(sample, final=False)
    except UnicodeDecodeError:
        raise DocumentParseError(
            "CSV/TSV file must be valid UTF-8 or BOM-marked UTF-16/UTF-32."
        ) from None
    if "\x00" in decoded:
        raise DocumentParseError("CSV/TSV content contains invalid null characters.")
    return encoding, _detect_delimiter(decoded, preferred)


class CsvTsvParser(DocumentParser):
    name = "csv_tsv"
    extensions = (".csv", ".tsv")
    media_types = ("text/csv", "text/tab-separated-values")

    def parse(self, filename: str, content: bytes) -> ParseResult:
        return self.parse_stream(filename, io.BytesIO(content))

    def parse_stream(self, filename: str, source: BinaryIO) -> ParseResult:
        """Read only the delimited prefix needed for semantic extraction."""
        encoding, delimiter = detect_delimited_layout(
            source.read(_DELIMITER_SAMPLE), filename
        )
        source.seek(0)
        row_limit = column_limit = False
        malformed = missing_values = 0
        headers: list[str] = []

        def parts(reader) -> Iterator[LocatedPart]:
            nonlocal row_limit, column_limit, malformed, missing_values, headers
            header = next((row for row in reader if row), None)
            if header is None:
                raise DocumentParseError("CSV/TSV file is empty.")
            header_width = len(header)
            column_limit = header_width > _MAX_COLS
            headers = header[:_MAX_COLS]
            yield (
                f"Columns ({len(headers)}): {', '.join(headers)}",
                {
                    "line": reader.line_num,
                },
            )
            for data_index, row in enumerate(reader, start=1):
                if data_index > _MAX_ROWS:
                    row_limit = True
                    return
                malformed += len(row) != header_width
                column_limit |= len(row) > _MAX_COLS
                cells = row[:_MAX_COLS]
                missing_values += sum(not value for value in cells)
                missing_values += max(0, len(headers) - len(cells))
                pairs = [
                    f"{headers[col] if col < len(headers) else f'col_{col}'}={value}"
                    for col, value in enumerate(cells)
                ]
                yield (
                    f"Row {data_index}: " + " | ".join(pairs),
                    {
                        "row": data_index,
                        "line": reader.line_num,
                    },
                )

        try:
            with io.TextIOWrapper(source, encoding=encoding, newline="") as stream:
                reader = csv.reader(stream, delimiter=delimiter, strict=True)
                try:
                    text, spans, text_limit = join_bounded_parts(
                        parts(reader), "\n", limit=MAX_EXTRACTED_CHARS
                    )
                except csv.Error:
                    raise DocumentParseError(
                        f"Malformed CSV/TSV record near line {reader.line_num}. "
                        "Check quoting and field sizes and export the file again."
                    ) from None
        except UnicodeDecodeError:
            raise DocumentParseError(
                "CSV/TSV file must be valid UTF-8 or BOM-marked UTF-16/UTF-32."
            ) from None

        warnings = []
        truncated = row_limit or column_limit or text_limit
        if truncated:
            warnings.append(
                "CSV/TSV extraction was truncated by row, column or text limits."
            )
        if malformed:
            warnings.append(f"{malformed} row(s) differ in width from the header.")
        if missing_values:
            warnings.append(f"{missing_values} field(s) are empty or missing.")
        return ParseResult(
            text=text,
            source_spans=spans,
            media_type=self.media_types[1]
            if delimiter == "\t"
            else self.media_types[0],
            metadata={
                "format": "tsv" if delimiter == "\t" else "csv",
                "encoding": encoding,
                "delimiter": delimiter,
                "columns": ", ".join(headers),
                "row_count": sum("row" in locator for _, _, locator in spans),
                "malformed_rows": malformed,
                "missing_fields": missing_values,
                "truncated": int(truncated),
                "completeness": "none"
                if not text
                else "partial"
                if truncated or malformed
                else "complete",
                "warnings": " ".join(warnings),
            },
        )
