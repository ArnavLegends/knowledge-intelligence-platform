"""PPTX presentation parser preserving slide numbers, titles, and tables."""

from __future__ import annotations

import io

from pptx import Presentation

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import DocumentParser, ParseResult


class PptxParser(DocumentParser):
    """Parses PPTX presentations into slide-scoped text and metadata."""

    name = "pptx"
    extensions = (".pptx",)
    media_types = (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )

    def parse(self, raw_bytes: bytes, filename: str) -> ParseResult:
        try:
            prs = Presentation(io.BytesIO(raw_bytes))
        except Exception as exc:
            raise DocumentParseError(f"Invalid or unreadable PPTX file: {exc}") from exc

        slides_out: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            title = ""
            if slide.shapes.title and slide.shapes.title.text:
                title = slide.shapes.title.text.strip()
            parts: list[str] = [f"## Slide {idx}" + (f": {title}" if title else "")]
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if txt and txt != title:
                        parts.append(txt)
                if shape.has_table:
                    for row in shape.table.rows:
                        cells = [c.text.strip() for c in row.cells]
                        parts.append(" | ".join(cells))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append(f"[Speaker Notes]: {notes}")
            slides_out.append("\n".join(parts))

        if not slides_out:
            raise DocumentParseError("PPTX file contains no slides.")

        return ParseResult(
            text="\n\n".join(slides_out),
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            metadata={"format": "pptx", "slide_count": len(prs.slides)},
        )

