"""Application-facing document ingestion service."""

from io import BytesIO
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from app.core.config import get_capacity_profile
from app.core.exceptions import AppException, DocumentParseError
from app.services.documents.models import Document
from app.services.documents.parsers.base import DocumentParser
from app.services.documents.parsers.registry import (
    ParserRegistry,
    build_default_registry,
)
from app.services.documents.validation import validate_upload

_OFFICE_FORMATS = {"docx", "pptx", "xlsx"}
_MAX_ARCHIVE_MEMBERS = 4096
_MAX_ARCHIVE_EXPANSION = 128 * 1024 * 1024
_MAX_MEMBER_BYTES = 32 * 1024 * 1024
_MAX_EXTRACTED_CHARS = 4_000_000


def _validate_office_archive(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > _MAX_ARCHIVE_MEMBERS
                or sum(entry.file_size for entry in entries) > _MAX_ARCHIVE_EXPANSION
                or any(
                    entry.file_size > _MAX_MEMBER_BYTES or entry.flag_bits & 1
                    for entry in entries
                )
            ):
                raise DocumentParseError(
                    "The Office file exceeds archive processing limits or is encrypted."
                )
    except BadZipFile as exc:
        raise DocumentParseError(
            "The Office file is not a readable document archive."
        ) from exc


class DocumentIngestionService:
    """Validate, select a parser, and produce a normalized Document."""

    def __init__(
        self,
        registry: ParserRegistry | None = None,
        max_upload_bytes: int | None = None,
    ) -> None:
        self._registry = registry or build_default_registry()
        self._max_upload_bytes = (
            max_upload_bytes
            if max_upload_bytes is not None
            else get_capacity_profile().max_upload_bytes
        )

    def read_upload(self, file: BinaryIO) -> bytes:
        content = file.read(self._max_upload_bytes + 1)
        if len(content) > self._max_upload_bytes:
            raise AppException(
                "The file exceeds the configured upload limit.",
                code="upload_too_large",
                status_code=413,
            )
        return content

    def ingest(
        self,
        filename: str | None,
        content: bytes,
        media_type: str | None = None,
    ) -> Document:
        import hashlib

        safe_name = validate_upload(filename, content, self._max_upload_bytes)
        parser: DocumentParser = self._registry.select(safe_name, media_type)
        if parser.name in _OFFICE_FORMATS:
            _validate_office_archive(content)
        parsed = parser.parse(safe_name, content)
        if len(parsed.text) > _MAX_EXTRACTED_CHARS:
            raise DocumentParseError(
                "Extracted text exceeds the limit. Split the file into smaller parts."
            )

        # Phase 1: Fix Document Idempotency
        # Generate deterministic document ID based on the exact raw content.
        # Identical file content yields identical document identity regardless
        # of filename.
        doc_id = hashlib.sha256(content).hexdigest()

        metadata = {**parsed.metadata, "parser": parser.name}
        if parsed.source_spans:
            metadata["source_spans"] = parsed.source_spans
        return Document.create(
            document_id=doc_id,
            filename=safe_name,
            media_type=parsed.media_type,
            text=parsed.text,
            metadata=metadata,
        )


def get_document_ingestion_service() -> DocumentIngestionService:
    """FastAPI dependency for document ingestion."""
    return DocumentIngestionService()
