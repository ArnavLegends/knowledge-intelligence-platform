"""Optional offline PDF OCR using bounded Poppler and Tesseract calls."""

import csv
import io
import os
import re
import shutil
import subprocess
from itertools import groupby

from pypdf import PageObject, PdfWriter

_MAX_PDF_BYTES = 32 * 1024 * 1024
_PAGE_PIXELS = 2000
_MAX_IMAGE_BYTES = _PAGE_PIXELS**2 + 1024
_MAX_TSV_BYTES = 1024 * 1024
_OCR_ENV_KEYS = {
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "TESSDATA_PREFIX",
}


class OcrUnavailable(RuntimeError):
    """Local OCR is disabled by an absent tool or unsupported language."""


class OcrPageError(RuntimeError):
    """A single page exceeded OCR limits or could not be recognized."""


def _run(args: list[str], data: bytes | None = None) -> bytes:
    try:
        environment = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in _OCR_ENV_KEYS
        }
        environment["OMP_THREAD_LIMIT"] = "1"
        result = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
            env=environment,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        raise OcrPageError("The local OCR process failed or timed out.") from None
    return result.stdout


class LocalPdfOcr:
    def __init__(self, language: str) -> None:
        renderer = shutil.which("pdftoppm")
        recognizer = shutil.which("tesseract")
        if not renderer or not recognizer:
            raise OcrUnavailable(
                "Local OCR needs Poppler (pdftoppm) and Tesseract on the server."
            )
        if not re.fullmatch(
            r"[a-zA-Z0-9_]{1,32}(?:\+[a-zA-Z0-9_]{1,32}){0,3}", language
        ):
            raise OcrUnavailable("The requested OCR language is unsupported.")
        try:
            available = _run([recognizer, "--list-langs"]).decode().splitlines()[1:]
        except (OcrPageError, UnicodeError):
            raise OcrUnavailable(
                "The local OCR languages could not be loaded."
            ) from None
        if not set(language.split("+")) <= set(available):
            raise OcrUnavailable(
                "The requested OCR language is unavailable on the server."
            )
        self._renderer = renderer
        self._recognizer = recognizer
        self._language = language

    def extract(self, page: PageObject) -> tuple[str, int]:
        # The caller has already opened and checked permissions on this page. Transfer
        # an isolated page through stdin, so the CLI never sees passwords or file paths.
        try:
            writer = PdfWriter()
            writer.add_page(page, excluded_keys=("/Annots",))
            buffer = io.BytesIO()
            writer.write(buffer)
        except Exception:
            raise OcrPageError("Could not prepare this page for local OCR.") from None
        if buffer.tell() > _MAX_PDF_BYTES:
            raise OcrPageError("The rendered page exceeds the OCR size limit.")
        image = _run(
            [
                self._renderer,
                "-singlefile",
                "-scale-to",
                str(_PAGE_PIXELS),
                "-gray",
                "-",
            ],
            buffer.getvalue(),
        )
        if not image.startswith(b"P5") or len(image) > _MAX_IMAGE_BYTES:
            raise OcrPageError("Could not render the page within local OCR limits.")
        tabular = _run(
            [self._recognizer, "stdin", "stdout", "-l", self._language, "tsv"], image
        )
        if len(tabular) > _MAX_TSV_BYTES:
            raise OcrPageError("The page exceeded the local OCR output limit.")
        return _recognized_text(tabular)


def _recognized_text(tabular: bytes) -> tuple[str, int]:
    words = []
    confidence = []
    output = io.StringIO(tabular.decode("utf-8", errors="replace"))
    for row in csv.DictReader(output, delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        try:
            score = float(row.get("conf") or "-1")
        except ValueError:
            continue
        if not 0 <= score <= 100:
            continue
        line = (row["block_num"], row["par_num"], row["line_num"])
        words.append((line, text))
        confidence.append(score)
    lines = [
        " ".join(word for _, word in row) for _, row in groupby(words, lambda w: w[0])
    ]
    return "\n".join(lines), round(
        sum(confidence) / len(confidence)
    ) if confidence else 0
