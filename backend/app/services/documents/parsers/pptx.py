"""PPTX extraction preserving slides, titles, groups, tables and optional notes."""

import io
from collections.abc import Iterable, Iterator

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)
from app.services.documents.parsers.office import validate_office_archive


def _walk_shapes(shapes: Iterable) -> Iterator:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk_shapes(shape.shapes)
        else:
            yield shape


class PptxParser(DocumentParser):
    name = "pptx"
    extensions = (".pptx", ".ppt")
    media_types = (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.ms-powerpoint",
    )

    def parse(
        self, filename: str, content: bytes, *, include_notes: bool = True
    ) -> ParseResult:
        validate_office_archive(filename, content, self.name)
        slides_with_text = unanalyzed_visuals = 0

        def located_slides() -> Iterator[LocatedPart]:
            nonlocal slides_with_text, unanalyzed_visuals
            for index, slide in enumerate(presentation.slides, start=1):
                title_shape = slide.shapes.title
                title_id = title_shape.shape_id if title_shape is not None else None
                title = title_shape.text.strip() if title_shape is not None else ""
                header = f"## Slide {index}" + (f": {title}" if title else "")
                parts = []
                for shape in _walk_shapes(slide.shapes):
                    if (
                        shape.has_text_frame
                        and shape.shape_id != title_id
                        and (shape_text := shape.text_frame.text.strip())
                    ):
                        parts.append(shape_text)
                    if shape.has_table:
                        for row in shape.table.rows:
                            cells = [cell.text.strip() for cell in row.cells]
                            if any(cells):
                                parts.append(" | ".join(cells))
                    elif shape.has_chart or shape.shape_type in {
                        MSO_SHAPE_TYPE.DIAGRAM,
                        MSO_SHAPE_TYPE.IGX_GRAPHIC,
                        MSO_SHAPE_TYPE.LINKED_PICTURE,
                        MSO_SHAPE_TYPE.PICTURE,
                    }:
                        unanalyzed_visuals += 1
                if include_notes and slide.has_notes_slide:
                    frame = slide.notes_slide.notes_text_frame
                    if frame is not None and (notes := frame.text.strip()):
                        parts.append(f"[Speaker Notes]: {notes}")
                slides_with_text += bool(title or parts)
                yield "\n".join((header, *parts)), {"slide": index}

        try:
            presentation = Presentation(io.BytesIO(content))
            text, spans, truncated = join_bounded_parts(
                located_slides(), "\n\n", limit=MAX_EXTRACTED_CHARS
            )
        except Exception:
            raise DocumentParseError(
                "Invalid or unreadable PPTX file. Open it in PowerPoint and save a "
                "new .pptx copy."
            ) from None
        if not len(presentation.slides):
            raise DocumentParseError("PPTX file contains no slides.")
        warnings = []
        if unanalyzed_visuals:
            warnings.append("Embedded images, charts, and diagrams were not analyzed.")
        if truncated:
            warnings.append("Slides were truncated at the extraction limit.")
        if not slides_with_text:
            warnings.append("The presentation contains no extractable slide text.")
        return ParseResult(
            text=text,
            source_spans=spans,
            media_type=self.media_types[0],
            metadata={
                "format": "pptx",
                "slide_count": len(presentation.slides),
                "extracted_slides": len(spans),
                "notes_included": int(include_notes),
                "unanalyzed_visuals": unanalyzed_visuals,
                "truncated": int(truncated),
                "completeness": (
                    "none"
                    if not slides_with_text or not text
                    else "partial"
                    if truncated or unanalyzed_visuals
                    else "complete"
                ),
                "warnings": " ".join(warnings),
            },
        )
