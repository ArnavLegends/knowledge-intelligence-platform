"""Document parser contract."""

from abc import ABC, abstractmethod
from collections.abc import Iterable

from pydantic import BaseModel, Field

SourceSpan = tuple[int, int, dict[str, str | int]]
LocatedPart = tuple[str, dict[str, str | int]]
MAX_EXTRACTED_CHARS = 4_000_000


def text_line_spans(text: str) -> list[SourceSpan]:
    """Locate continuous text in source line ranges without splitting the text."""
    spans = []
    start = newline = 0
    line = start_line = 1
    while (newline := text.find("\n", newline)) != -1:
        newline += 1
        if line - start_line >= 99:
            spans.append((start, newline, {"line": start_line, "line_end": line}))
            start, start_line = newline, line + 1
        line += 1
    if start < len(text):
        if text.endswith("\n"):
            line -= 1
        spans.append((start, len(text), {"line": start_line, "line_end": line}))
    return spans


def join_located_parts(
    parts: Iterable[LocatedPart], separator: str
) -> tuple[str, list[SourceSpan]]:
    text, spans, _ = join_bounded_parts(parts, separator, limit=None)
    return text, spans


def join_bounded_parts(
    parts: Iterable[LocatedPart], separator: str, *, limit: int | None = None
) -> tuple[str, list[SourceSpan], bool]:
    """Combine whole source units and report when the text budget is exhausted."""
    text = []
    spans = []
    start = 0
    truncated = False
    for content, locator in parts:
        end = start + len(content)
        if limit is not None and end > limit:
            truncated = True
            break
        text.append(content)
        if locator and end > start:
            spans.append((start, end, locator))
        start = end + len(separator)
    return separator.join(text), spans, truncated


class ParseResult(BaseModel):
    """Text and metadata extracted by a parser."""

    text: str
    media_type: str
    metadata: dict[str, str | int]
    source_spans: list[SourceSpan] = Field(default_factory=list)


class DocumentParser(ABC):
    """Contract that every document parser must implement."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable parser identifier."""

    @property
    @abstractmethod
    def extensions(self) -> tuple[str, ...]:
        """Filename extensions this parser accepts, including the leading dot."""

    @property
    @abstractmethod
    def media_types(self) -> tuple[str, ...]:
        """MIME types this parser accepts."""

    @abstractmethod
    def parse(self, filename: str, content: bytes) -> ParseResult:
        """Extract text from raw file bytes."""
