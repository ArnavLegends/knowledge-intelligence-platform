"""PDF parser with permission checks and page-level extraction quality."""

import io
import logging
from collections.abc import Callable, Iterator

from pypdf import PdfReader
from pypdf.constants import UserAccessPermissions
from pypdf.errors import DependencyError

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.base import (
    MAX_EXTRACTED_CHARS,
    DocumentParser,
    LocatedPart,
    ParseResult,
    join_bounded_parts,
)
from app.services.documents.parsers.ocr import LocalPdfOcr, OcrPageError, OcrUnavailable

_MAX_PDF_PAGES = 2000
_MAX_OCR_PAGES = 50

# pypdf diagnostics may interpolate malformed objects that contain document text.
# Surface extraction issues through the parser's sanitized errors and warnings.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)


class PdfPasswordRequired(DocumentParseError):
    """Open this PDF again only after the user supplies a valid password."""

    code = "pdf_password_required"


class PdfExtractionRestricted(DocumentParseError):
    code = "pdf_extraction_restricted"


class PdfEncryptionUnsupported(DocumentParseError):
    code = "pdf_encryption_unsupported"


class DocumentParseCancelled(DocumentParseError):
    code = "document_parse_cancelled"


def _check_cancelled(is_cancelled: Callable[[], bool] | None) -> None:
    if is_cancelled is not None and is_cancelled():
        raise DocumentParseCancelled("Document extraction was cancelled.")


def _open_pdf(content: bytes, password: str | None) -> tuple[PdfReader, str]:
    try:
        if not content.startswith(b"%PDF-"):
            raise ValueError("Missing PDF header")
        pdf = PdfReader(io.BytesIO(content))
        encryption = "none"
        if pdf.is_encrypted:
            if pdf.decrypt(""):
                encryption = "empty_user_password"
            elif password is not None and pdf.decrypt(password):
                encryption = "password"
            else:
                message = (
                    "This PDF requires an opening password."
                    if password is None
                    else "The supplied PDF password was incorrect."
                )
                raise PdfPasswordRequired(message)
            permissions = pdf.user_access_permissions
            if (
                permissions is None
                or getattr(pdf, "are_permissions_valid", None) is False
                or not (permissions & UserAccessPermissions.EXTRACT)
            ):
                raise PdfExtractionRestricted(
                    "This PDF's permissions restrict text extraction. Request an "
                    "extraction-enabled copy from the document owner."
                )
        return pdf, encryption
    except (NotImplementedError, DependencyError):
        raise PdfEncryptionUnsupported(
            "This PDF uses an unsupported encryption method or needs optional "
            "PDF cryptography support. Request a compatible, extraction-enabled copy."
        ) from None
    except DocumentParseError:
        raise
    except Exception:
        raise DocumentParseError(
            "Could not read PDF file: corrupted, unreadable or invalid PDF content."
        ) from None


class PdfParser(DocumentParser):
    """Extract text from authorized PDF pages and optionally OCR scanned pages."""

    name = "pdf"
    extensions = (".pdf",)
    media_types = ("application/pdf",)

    def parse(
        self,
        filename: str,
        content: bytes,
        *,
        password: str | None = None,
        ocr: bool = False,
        ocr_language: str = "eng",
        on_progress: Callable[[int, int], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ParseResult:
        _check_cancelled(is_cancelled)
        pdf, encryption = _open_pdf(content, password)
        try:
            page_count = len(pdf.pages)
        except Exception:
            raise DocumentParseError(
                "Could not read PDF file: its page structure is corrupted."
            ) from None
        if page_count > _MAX_PDF_PAGES:
            raise DocumentParseError(
                "Split this PDF into files of at most 2,000 pages."
            )

        text_pages = scanned_pages = untextual_pages = unreadable_pages = (
            missing_pages
        ) = 0
        ocr_attempts = 0
        ocr_scores: list[int] = []
        warnings: list[str] = []
        engine: LocalPdfOcr | None = None
        ocr_unavailable = False

        def pages() -> Iterator[LocatedPart]:
            nonlocal engine, ocr_unavailable, ocr_attempts
            nonlocal \
                text_pages, \
                scanned_pages, \
                untextual_pages, \
                unreadable_pages, \
                missing_pages
            if on_progress is not None:
                on_progress(0, page_count)
            for page_number in range(1, page_count + 1):
                _check_cancelled(is_cancelled)
                locator: dict[str, str | int] = {"page": page_number}
                try:
                    page = pdf.pages[page_number - 1]
                    native = (page.extract_text() or "").replace("\ufeff", "")
                    native = native.replace("\r\n", "\n").replace("\r", "\n").strip()
                    has_image = len(native) < 16 and bool(page.images.keys())
                    stream = (
                        page.get_contents() if not native and not has_image else None
                    )
                    other_content = stream is not None and bool(
                        stream.get_data().strip()
                    )
                except Exception:
                    unreadable_pages += 1
                    missing_pages += 1
                    if on_progress is not None:
                        on_progress(page_number, page_count)
                    continue

                text_pages += bool(native)
                scanned_pages += has_image
                untextual_pages += other_content
                needs_ocr = has_image or other_content
                if (
                    needs_ocr
                    and ocr
                    and not ocr_unavailable
                    and ocr_attempts < _MAX_OCR_PAGES
                ):
                    try:
                        if engine is None:
                            engine = LocalPdfOcr(ocr_language)
                        ocr_attempts += 1
                        recognized, confidence = engine.extract(page)
                        if len(recognized) > len(native):
                            native = recognized
                            ocr_scores.append(confidence)
                            locator.update(extraction="ocr", ocr_confidence=confidence)
                    except OcrUnavailable as exc:
                        warnings.append(str(exc))
                        ocr_unavailable = True
                    except OcrPageError:
                        pass
                    _check_cancelled(is_cancelled)
                if needs_ocr and locator.get("extraction") != "ocr":
                    missing_pages += 1
                if on_progress is not None:
                    on_progress(page_number, page_count)
                if native:
                    yield native, locator

        text, spans, truncated = join_bounded_parts(
            pages(), "\n\n", limit=MAX_EXTRACTED_CHARS
        )
        if truncated:
            raise DocumentParseError(
                "This PDF contains too much text. Split it into smaller files."
            )
        if unreadable_pages:
            warnings.append(f"{unreadable_pages} PDF page(s) could not be read.")
        if scanned_pages or untextual_pages:
            if not ocr:
                warnings.append(
                    "Some pages have insufficient selectable text. Enable OCR to "
                    "extract scanned content."
                )
            elif (
                ocr_attempts >= _MAX_OCR_PAGES
                and scanned_pages + untextual_pages > _MAX_OCR_PAGES
            ):
                warnings.append(f"OCR is limited to {_MAX_OCR_PAGES} pages per PDF.")
            if ocr_attempts and len(ocr_scores) < ocr_attempts:
                warnings.append(
                    "OCR did not recover additional text from some pages. Image "
                    "quality may be too low."
                )
        if ocr_scores:
            warnings.append("OCR text is machine-recognized and may contain errors.")
            if min(ocr_scores) < 65:
                warnings.append(
                    "Some OCR results have low recognition confidence. Verify them "
                    "against the source."
                )
        if not text and not warnings:
            warnings.append("The PDF contains no extractable text.")

        metadata: dict[str, str | int] = {
            "parser": self.name,
            "filename": filename,
            "size_bytes": len(content),
            "pages": page_count,
            "encryption": encryption,
            "text_pages": text_pages,
            "scanned_pages": scanned_pages,
            "nontext_pages": untextual_pages,
            "unreadable_pages": unreadable_pages,
            "ocr_pages": len(ocr_scores),
            "completeness": (
                "none" if not text else "partial" if missing_pages else "complete"
            ),
            "warnings": " ".join(warnings),
        }
        if ocr_scores:
            metadata["ocr_mean_confidence"] = round(sum(ocr_scores) / len(ocr_scores))
        try:
            info = pdf.metadata
            if info:
                if info.title:
                    metadata["title"] = info.title
                if info.author:
                    metadata["author"] = info.author
        except Exception:
            metadata["warnings"] += " Optional PDF metadata could not be read."
        return ParseResult(
            text=text,
            media_type=self.media_types[0],
            metadata=metadata,
            source_spans=spans,
        )
