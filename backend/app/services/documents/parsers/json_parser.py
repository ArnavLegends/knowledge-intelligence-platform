"""JSON extraction with stable value paths and explicit truncation limits."""

import json
import math
from collections.abc import Iterator
from typing import Any

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)

_MAX_ENTRIES = 5000
_MAX_DEPTH = 128


def _invalid_number(_value: str) -> None:
    raise ValueError("Non-finite JSON number")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        _invalid_number(value)
    return parsed


def _unique_object(entries: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(entries)
    if len(result) != len(entries):
        raise ValueError("Duplicate JSON property")
    return result


def _flatten(obj: Any, path: str = "$", depth: int = 0) -> Iterator[LocatedPart]:
    if depth > _MAX_DEPTH:
        raise DocumentParseError(
            "JSON is nested too deeply. Split the file and upload it again."
        )
    if isinstance(obj, dict):
        for key, value in obj.items():
            part = (
                f".{key}"
                if key.isidentifier()
                else f"[{json.dumps(key, ensure_ascii=True)}]"
            )
            yield from _flatten(value, f"{path}{part}", depth + 1)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from _flatten(value, f"{path}[{index}]", depth + 1)
    else:
        text = str(obj).encode("utf-8", errors="backslashreplace").decode("utf-8")
        yield f"{path}: {text}", {"path": path}


class JsonParser(DocumentParser):
    name = "json"
    extensions = (".json",)
    media_types = ("application/json",)

    def parse(self, filename: str, content: bytes) -> ParseResult:
        try:
            data = json.loads(
                content,
                parse_constant=_invalid_number,
                parse_float=_finite_float,
                object_pairs_hook=_unique_object,
            )
        except json.JSONDecodeError as exc:
            raise DocumentParseError(
                f"Invalid JSON file at line {exc.lineno}, column {exc.colno}."
            ) from None
        except RecursionError:
            raise DocumentParseError(
                "JSON is nested too deeply. Split the file and upload it again."
            ) from None
        except (ValueError, UnicodeError):
            raise DocumentParseError(
                "Invalid JSON file: check its encoding, numeric values and duplicate "
                "properties."
            ) from None

        truncated = False

        def bounded_parts() -> Iterator[LocatedPart]:
            nonlocal truncated
            for index, part in enumerate(_flatten(data)):
                if index >= _MAX_ENTRIES:
                    truncated = True
                    return
                yield part

        text, spans, text_truncated = join_bounded_parts(
            bounded_parts(), "\n", limit=MAX_EXTRACTED_CHARS
        )
        truncated |= text_truncated
        if not spans and not truncated:
            raise DocumentParseError("JSON file contains no extractable values.")
        return ParseResult(
            text=text,
            source_spans=spans,
            media_type=self.media_types[0],
            metadata={
                "format": "json",
                "root_type": type(data).__name__,
                "entry_count": len(spans),
                "truncated": int(truncated),
                "completeness": "none"
                if not text
                else "partial"
                if truncated
                else "complete",
                "warnings": "JSON extraction was truncated by entry or text limits."
                if truncated
                else "",
            },
        )
