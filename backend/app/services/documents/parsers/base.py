"""Document parser contract."""

from abc import ABC, abstractmethod
from collections.abc import Iterable

from pydantic import BaseModel, Field

SourceSpan = tuple[int, int, dict[str, str | int]]


def join_located_parts(
    parts: Iterable[tuple[str, dict[str, str | int]]], separator: str
) -> tuple[str, list[SourceSpan]]:
    text = []
    spans = []
    start = 0
    for content, locator in parts:
        text.append(content)
        end = start + len(content)
        if locator and end > start:
            spans.append((start, end, locator))
        start = end + len(separator)
    return separator.join(text), spans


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
