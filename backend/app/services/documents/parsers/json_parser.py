"""JSON document parser with bounded depth and path flattening."""

from __future__ import annotations

import json
from typing import Any

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import DocumentParser, ParseResult

_MAX_LINES = 5000


def _flatten_json(
    obj: Any, prefix: str = "$", out: list[str] | None = None
) -> list[str]:
    if out is None:
        out = []
    if len(out) >= _MAX_LINES:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_json(v, f"{prefix}.{k}", out)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _flatten_json(item, f"{prefix}[{idx}]", out)
    else:
        out.append(f"{prefix}: {obj}")
    return out


class JsonParser(DocumentParser):
    """Parses JSON files into path-indexed text."""

    name = "json"
    extensions = (".json",)
    media_types = ("application/json",)

    def parse(self, raw_bytes: bytes, filename: str) -> ParseResult:
        try:
            data = json.loads(raw_bytes.decode("utf-8-sig"))
        except Exception as exc:
            raise DocumentParseError(f"Invalid JSON file: {exc}") from exc

        lines = _flatten_json(data)
        if not lines:
            raise DocumentParseError("JSON file contains no extractable values.")

        return ParseResult(
            text="\n".join(lines),
            media_type="application/json",
            metadata={
                "format": "json",
                "root_type": type(data).__name__,
                "entry_count": len(lines),
            },
        )
