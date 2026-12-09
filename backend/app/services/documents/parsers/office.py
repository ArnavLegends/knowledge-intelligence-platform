"""Identify Office containers and enforce bounds before opening document parts."""

from io import BytesIO
from pathlib import Path, PurePosixPath
from struct import unpack_from
from zipfile import BadZipFile, ZipFile, is_zipfile

from lxml import etree

from app.core.exceptions import DocumentParseError

_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_MAX_ARCHIVE_MEMBERS = 4096
_MAX_ARCHIVE_EXPANSION = 128 * 1024 * 1024
_MAX_MEMBER_BYTES = 32 * 1024 * 1024
_MAX_MANIFEST_BYTES = 1024 * 1024
_MANIFEST = "[Content_Types].xml"
_CONTENT_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_MODERN_TYPES = {
    (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document.main+xml"
    ): "docx",
    (
        "application/vnd.openxmlformats-officedocument."
        "presentationml.presentation.main+xml"
    ): "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml": (
        "xlsx"
    ),
}
_LEGACY_NAMES = {
    "WordDocument": "DOC",
    "PowerPoint Document": "PPT",
    "Workbook": "XLS",
    "Book": "XLS",
}
_OFFICE_EXTENSIONS = {".doc", ".ppt", ".xls", ".docx", ".pptx", ".xlsx"}
_END_OF_CHAIN = 0xFFFFFFFE


class OfficeFormatError(DocumentParseError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _ole_stream_names(content: bytes) -> set[str]:
    """Read the names of directory streams without opening OLE payload data."""
    if len(content) < 512 or content[28:30] != b"\xfe\xff":
        raise ValueError("Invalid OLE header")
    version = unpack_from("<H", content, 26)[0]
    sector_shift = unpack_from("<H", content, 30)[0]
    if (version, sector_shift) not in {(3, 9), (4, 12)}:
        raise ValueError("Invalid OLE sector size")
    sector_size = 1 << sector_shift
    sectors = len(content) // sector_size - 1

    def read_sector(index: int) -> bytes:
        if not 0 <= index < sectors:
            raise ValueError("Invalid OLE sector reference")
        offset = (index + 1) * sector_size
        return content[offset : offset + sector_size]

    fat_count, directory = unpack_from("<II", content, 44)
    difat, difat_count = unpack_from("<II", content, 68)
    if not 1 <= fat_count <= sectors or difat_count > min(sectors, 64):
        raise ValueError("Invalid OLE allocation table")
    fat = list(unpack_from("<109I", content, 76))
    fat_entries = sector_size // 4
    difat_seen = set()
    for _ in range(difat_count):
        if difat in difat_seen:
            raise ValueError("Cyclic OLE allocation table")
        difat_seen.add(difat)
        block = unpack_from(f"<{fat_entries}I", read_sector(difat))
        fat.extend(block[:-1])
        difat = block[-1]

    names = set()
    seen = set()
    while directory != _END_OF_CHAIN:
        if directory in seen or len(seen) >= 128:
            raise ValueError("Unbounded OLE directory")
        block = read_sector(directory)
        if not seen and block[66] != 5:
            raise ValueError("Missing OLE root directory entry")
        seen.add(directory)
        for offset in range(0, sector_size, 128):
            name_size, kind = unpack_from("<HB", block, offset + 64)
            if kind == 2 and 2 <= name_size <= 64 and name_size % 2 == 0:
                name = block[offset : offset + name_size - 2].decode("utf-16-le")
                names.add(name)
        fat_sector, fat_index = divmod(directory, fat_entries)
        if fat_sector >= min(fat_count, len(fat)):
            raise ValueError("Invalid OLE directory allocation")
        directory = unpack_from("<I", read_sector(fat[fat_sector]), fat_index * 4)[0]
    return names


def _reject_ole(content: bytes, expected: str) -> None:
    recovery = f"Open it in Office and save a new, unprotected .{expected} copy."
    try:
        streams = _ole_stream_names(content)
    except ValueError:
        raise OfficeFormatError(
            f"The Office file contains a malformed OLE container. {recovery}",
            code="office_malformed_ole",
        ) from None
    if {"EncryptionInfo", "EncryptedPackage"} <= streams:
        raise OfficeFormatError(
            f"The document is an encrypted Office container. {recovery}",
            code="office_encrypted",
        )
    legacy = next(
        (fmt for stream, fmt in _LEGACY_NAMES.items() if stream in streams), None
    )
    if legacy:
        raise OfficeFormatError(
            f"The document uses the legacy {legacy} Office format. {recovery}",
            code="office_legacy_format",
        )
    raise OfficeFormatError(
        f"The file is an unsupported OLE Office variant. {recovery}",
        code="office_unsupported_variant",
    )


def validate_office_archive(filename: str, content: bytes, expected: str) -> None:
    """Identify OLE, valid OOXML and wrong variants before opening any document."""
    if content.startswith(_OLE_SIGNATURE):
        _reject_ole(content, expected)
    stream = BytesIO(content)
    if not content.startswith(_ZIP_SIGNATURES) and not is_zipfile(stream):
        raise OfficeFormatError(
            f"Could not read {expected.upper()} file: the content has a different "
            f"format. Open it in Office and resave it as .{expected}.",
            code="office_extension_mismatch",
        )
    try:
        with ZipFile(stream) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if any(entry.flag_bits & 1 for entry in entries):
                raise OfficeFormatError(
                    "The Office archive contains encrypted members. Save an "
                    "unprotected copy in Office.",
                    code="office_encrypted",
                )
            if (
                len(entries) > _MAX_ARCHIVE_MEMBERS
                or sum(entry.file_size for entry in entries) > _MAX_ARCHIVE_EXPANSION
                or any(entry.file_size > _MAX_MEMBER_BYTES for entry in entries)
            ):
                raise OfficeFormatError(
                    "The Office archive exceeds processing limits. Split it into "
                    "smaller files and upload them separately.",
                    code="office_archive_limit",
                )
            if len(names) != len(entries) or any(
                path.startswith("/")
                or "\\" in path
                or ".." in PurePosixPath(path).parts
                for path in names
            ):
                raise BadZipFile("Ambiguous archive member name")
            if _MANIFEST not in names:
                raise OfficeFormatError(
                    "The ZIP is not a supported OOXML Office document. Open it in "
                    f"Office and save a new .{expected} copy.",
                    code="office_unsupported_variant",
                )
            if archive.getinfo(_MANIFEST).file_size > _MAX_MANIFEST_BYTES:
                raise OfficeFormatError(
                    "The Office content manifest exceeds processing limits.",
                    code="office_archive_limit",
                )
            manifest = etree.fromstring(
                archive.read(_MANIFEST),
                parser=etree.XMLParser(resolve_entities=False, no_network=True),
            )
            if (
                manifest.tag != f"{_CONTENT_TYPES}Types"
                or manifest.getroottree().docinfo.doctype
            ):
                raise BadZipFile("Unexpected Office content manifest")
            candidates = [
                (
                    _MODERN_TYPES[entry.get("ContentType")],
                    entry.get("PartName", "").lstrip("/"),
                )
                for entry in manifest
                if entry.tag == f"{_CONTENT_TYPES}Override"
                and entry.get("ContentType") in _MODERN_TYPES
            ]
            if len(candidates) > 1 or any(path not in names for _, path in candidates):
                raise BadZipFile("Missing or ambiguous OOXML document part")
    except (
        BadZipFile,
        etree.XMLSyntaxError,
        NotImplementedError,
        OSError,
        RuntimeError,
    ):
        raise OfficeFormatError(
            f"Could not read {expected.upper()} file: the Office archive is malformed. "
            f"Open it in Office and save a new .{expected} copy.",
            code="office_malformed_archive",
        ) from None

    if not candidates:
        raise OfficeFormatError(
            "This Office variant is unsupported. Open it in Office and save a new "
            f".{expected} copy.",
            code="office_unsupported_variant",
        )
    actual, _ = candidates[0]
    extension = Path(filename).suffix.lower()
    if actual != expected or (
        extension in _OFFICE_EXTENSIONS and extension != f".{actual}"
    ):
        raise OfficeFormatError(
            f"The file contains {actual.upper()} data. Use the .{actual} extension "
            "or save a new copy in the intended format.",
            code="office_extension_mismatch",
        )
