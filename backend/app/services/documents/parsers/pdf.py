"""PDF document parser."""

import io

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import DocumentParser, ParseResult

_MAX_PDF_PAGES = 2000
_MAX_PDF_TEXT = 4_000_000


class PdfParser(DocumentParser):
    """Parses `.pdf` files extracting text using pypdf."""

    @property
    def name(self) -> str:
        return "pdf"

    @property
    def extensions(self) -> tuple[str, ...]:
        return (".pdf",)

    @property
    def media_types(self) -> tuple[str, ...]:
        return ("application/pdf",)

    def parse(self, filename: str, content: bytes) -> ParseResult:
        if PdfReader is None:
            raise DocumentParseError("PDF parsing requires the 'pypdf' package.")

        try:
            pdf = PdfReader(io.BytesIO(content))
            if getattr(pdf, "is_encrypted", False):
                raise DocumentParseError(
                    "Could not read PDF file: Encrypted or password-protected"
                    " PDF files are not supported."
                )
            page_count = len(pdf.pages)
            if page_count > _MAX_PDF_PAGES:
                raise DocumentParseError(
                    "Split this PDF into files of at most 2,000 pages."
                )
        except DocumentParseError:
            raise
        except Exception as exc:
            raise DocumentParseError(
                "Could not read PDF file: Corrupted, unreadable, or"
                " invalid PDF content."
            ) from exc

        text_parts: list[str] = []
        spans = []
        length = 0
        unreadable_pages = 0
        for page_number, page in enumerate(pdf.pages, start=1):
            try:
                page_text = (
                    (page.extract_text() or "")
                    .replace("\ufeff", "")
                    .replace("\r\n", "\n")
                    .replace("\r", "\n")
                    .strip()
                )
            except Exception:
                unreadable_pages += 1
                continue
            if page_text:
                start = length + (2 if text_parts else 0)
                length = start + len(page_text)
                if length > _MAX_PDF_TEXT:
                    raise DocumentParseError(
                        "This PDF contains too much text. Split it into smaller files."
                    )
                text_parts.append(page_text)
                spans.append((start, length, {"page": page_number}))

        metadata = {
            "parser": self.name,
            "filename": filename,
            "size_bytes": len(content),
            "pages": page_count,
            "unreadable_pages": unreadable_pages,
        }

        # Add optional PDF metadata if available
        if pdf.metadata:
            if pdf.metadata.title:
                metadata["title"] = pdf.metadata.title
            if pdf.metadata.author:
                metadata["author"] = pdf.metadata.author

        return ParseResult(
            text="\n\n".join(text_parts),
            media_type="application/pdf",
            metadata=metadata,
            source_spans=spans,
        )
