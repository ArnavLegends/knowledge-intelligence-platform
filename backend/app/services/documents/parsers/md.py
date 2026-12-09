"""Markdown document parser."""

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    ParseResult,
    text_line_spans,
)


class MarkdownParser(DocumentParser):
    """Parses `.md` and `.markdown` files as UTF-8 text."""

    @property
    def name(self) -> str:
        return "markdown"

    @property
    def extensions(self) -> tuple[str, ...]:
        return (".md", ".markdown")

    @property
    def media_types(self) -> tuple[str, ...]:
        return ("text/markdown",)

    def parse(self, filename: str, content: bytes) -> ParseResult:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentParseError(
                "File could not be decoded as UTF-8 Markdown text."
            ) from exc

        text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
        if len(text) > MAX_EXTRACTED_CHARS:
            raise DocumentParseError(
                "Extracted text exceeds the limit. Split the file into smaller parts."
            )
        return ParseResult(
            text=text,
            media_type="text/markdown",
            source_spans=text_line_spans(text),
            metadata={
                "parser": self.name,
                "encoding": "utf-8",
                "filename": filename,
                "size_bytes": len(content),
                "completeness": "complete" if text.strip() else "none",
                "warnings": "" if text.strip() else "The document contains no text.",
            },
        )
