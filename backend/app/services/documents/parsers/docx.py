"""DOCX extraction in document order, including section and table content."""

import io
from collections.abc import Iterator

from docx import Document
from docx.oxml.ns import qn

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)
from app.services.documents.parsers.office import validate_office_archive

_PARAGRAPH = qn("w:p")
_PARAGRAPH_PROPERTIES = qn("w:pPr")
_TEXTBOX = qn("w:txbxContent")
_TABLE = qn("w:tbl")
_SECTION_PROPERTIES = qn("w:sectPr")
_TEXT = qn("w:t")
_BREAKS = {qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n"}
_EXCLUDED = {qn("w:del"), qn("w:moveFrom"), _PARAGRAPH_PROPERTIES}
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def _children(node):
    if node.tag == f"{_MC}AlternateContent":
        branch = next(iter(node), None)
        return () if branch is None else branch
    return node


def _inline_text(node) -> Iterator[str]:
    for child in _children(node):
        if child.tag in _EXCLUDED or child.tag == _TEXTBOX:
            continue
        if child.tag == _TEXT:
            yield child.text or ""
        elif child.tag in _BREAKS:
            yield _BREAKS[child.tag]
        else:
            yield from _inline_text(child)


def _textboxes(node) -> Iterator:
    for child in _children(node):
        if child.tag == _TEXTBOX:
            yield child
        elif child.tag not in _EXCLUDED:
            yield from _textboxes(child)


def _extract_block(node, section: int, structure: str) -> Iterator[LocatedPart]:
    if node.tag == _PARAGRAPH:
        text = "".join(_inline_text(node)).replace("\ufeff", "").strip()
        if text:
            locator: dict[str, str | int] = {"section": section, "structure": structure}
            properties = node.find(_PARAGRAPH_PROPERTIES)
            if properties is not None:
                style = properties.find(qn("w:pStyle"))
                if style is not None:
                    style_name = style.get(qn("w:val"), "")
                    if style_name.startswith("Heading"):
                        locator["heading"] = style_name
            yield text, locator
        for textbox in _textboxes(node):
            yield from _extract_block(textbox, section, "text_box")
    elif node.tag not in _EXCLUDED:
        for child in _children(node):
            yield from _extract_block(
                child, section, "table" if node.tag == _TABLE else structure
            )


def _section_boundary(paragraph) -> bool:
    properties = paragraph.find(_PARAGRAPH_PROPERTIES)
    return properties is not None and properties.find(_SECTION_PROPERTIES) is not None


def _margins(section, number: int, structure: str) -> Iterator[LocatedPart]:
    for prefix in ("", "first_page_", "even_page_"):
        part = getattr(section, f"{prefix}{structure}")
        if not part.is_linked_to_previous:
            yield from _extract_block(part._element, number, structure)


def _parts(doc) -> Iterator[LocatedPart]:
    sections = doc.sections
    section_index = 0
    yield from _margins(sections[0], 1, "header")
    for node in doc.element.body:
        if node.tag == _SECTION_PROPERTIES:
            continue
        yield from _extract_block(node, section_index + 1, "body")
        if _section_boundary(node) and section_index + 1 < len(sections):
            yield from _margins(sections[section_index], section_index + 1, "footer")
            section_index += 1
            yield from _margins(sections[section_index], section_index + 1, "header")
    yield from _margins(sections[section_index], section_index + 1, "footer")


class DocxParser(DocumentParser):
    name = "docx"
    extensions = (".docx", ".doc")
    media_types = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    )

    def parse(self, filename: str, content: bytes) -> ParseResult:
        validate_office_archive(filename, content, self.name)
        try:
            doc = Document(io.BytesIO(content))
            text, spans, truncated = join_bounded_parts(
                _parts(doc), "\n\n", limit=MAX_EXTRACTED_CHARS
            )
        except Exception:
            raise DocumentParseError(
                "Could not read DOCX file: corrupted or unreadable Word content. "
                "Open it in Word and save a new .docx copy."
            ) from None
        warnings = []
        if truncated:
            warnings.append("Text was truncated at the extraction limit.")
        if not text:
            warnings.append("The document contains no text in supported structures.")
        if next(doc.element.iter(qn("a:blip")), None) is not None:
            warnings.append("Embedded images were not analyzed.")
        metadata = {
            "parser": self.name,
            "filename": filename,
            "size_bytes": len(content),
            "sections": len(doc.sections),
            "truncated": int(truncated),
            "completeness": "none"
            if not text
            else "partial"
            if truncated
            else "complete",
            "warnings": " ".join(warnings),
        }
        if doc.core_properties.title:
            metadata["title"] = doc.core_properties.title
        if doc.core_properties.author:
            metadata["author"] = doc.core_properties.author
        return ParseResult(
            text=text,
            media_type=self.media_types[0],
            metadata=metadata,
            source_spans=spans,
        )
