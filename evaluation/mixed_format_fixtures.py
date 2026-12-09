"""Original synthetic fixtures for the mixed-format retrieval evaluation."""

import io
import re
from dataclasses import dataclass
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


@dataclass(frozen=True)
class SourceFixture:
    alias: str
    filename: str
    content: bytes
    password: str | None = None


def _office_bytes(document) -> bytes:
    """Normalize ZIP metadata and package timestamps for repeatable source IDs."""
    generated = io.BytesIO()
    document.save(generated)
    normalized = io.BytesIO()
    with ZipFile(generated) as original, ZipFile(normalized, "w") as archive:
        for filename in sorted(original.namelist()):
            member = original.read(filename)
            if filename == "docProps/core.xml":
                member = re.sub(
                    rb">\d{4}-\d{2}-\d{2}T[^<]{1,32}</",
                    b">2000-01-01T00:00:00Z</",
                    member,
                )
            entry = ZipInfo(filename, date_time=(2000, 1, 1, 0, 0, 0))
            archive.writestr(entry, member, compress_type=ZIP_STORED)
    return normalized.getvalue()


def _retention_pdf(password: str) -> bytes:
    pdf = PdfWriter()
    page = pdf.add_blank_page(612, 792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    instructions = DecodedStreamObject()
    instructions.set_data(
        b"BT /F1 12 Tf 30 700 Td "
        b"(ORION telemetry storage policy published in 2025.) Tj "
        b"0 -20 Td (Retention limit for 2026: 180 days.) Tj ET"
    )
    page[NameObject("/Contents")] = pdf._add_object(instructions)
    pdf.add_metadata({"/Title": "Synthetic telemetry policy, 2025"})
    # RC4 is limited to this disposable fixture and keeps its source ID reproducible.
    pdf.encrypt(password, "fixture-owner", algorithm="RC4-128")
    output = io.BytesIO()
    pdf.write(output)
    return output.getvalue()


def _retention_docx() -> bytes:
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "ORION telemetry retention storage policy"
    table.cell(0, 1).text = "Effective 2026"
    table.cell(1, 0).text = "ORION telemetry operational retention limit"
    table.cell(1, 1).text = "90 days"
    return _office_bytes(doc)


def _orientation_pptx() -> bytes:
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[5])
    slide.shapes.title.text = "ORION Harmonic Beacon Orientation"
    body = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(2))
    body.text = "The backup transmitter for the Harmonic Beacon uses channel Delta."
    slide = doc.slides.add_slide(doc.slide_layouts[5])
    slide.shapes.title.text = "Français — plan de réception"
    return _office_bytes(doc)


def _forecast_xlsx() -> bytes:
    doc = Workbook()
    sheet = doc.active
    sheet.title = "ScenarioForecast"
    sheet.append(["Forecast Code", "Period", "Projected Revenue"])
    sheet.append(["QF-JJ17", "Q4", 26])
    return _office_bytes(doc)


def _scanned_pdf() -> bytes:
    page = Image.new("RGB", (1200, 440), "white")
    draw = ImageDraw.Draw(page)
    draw.text(
        (60, 90),
        "SAFFRON GATE CALIBRATION",
        font=ImageFont.load_default(size=60),
        fill="black",
    )
    draw.text(
        (60, 210),
        "Keep the amber lens sealed.",
        font=ImageFont.load_default(size=44),
        fill="black",
    )
    output = io.BytesIO()
    page.save(
        output,
        format="PDF",
        resolution=144,
        creationDate="D:20000101000000Z",
        modDate="D:20000101000000Z",
    )
    return output.getvalue()


def _logbook(identifier: str) -> bytes:
    lines = [
        f"Entry {index:03d}. Operators document routine bracket inspections before dispatch."
        for index in range(1, 126)
    ]
    lines[110] = (
        f"Entry 111. Calibration order {identifier} replaces the tungsten actuator."
    )
    return "\n".join(lines).encode("utf-8")


def build_fixtures() -> tuple[SourceFixture, ...]:
    """Generate only repository-authored synthetic content and in-memory Office files."""
    pdf_password = "synthetic-evaluation-password"
    maintenance = _logbook("HMX-4301")
    return (
        SourceFixture(
            "retention-2025",
            "orion-retention-2025.pdf",
            _retention_pdf(pdf_password),
            pdf_password,
        ),
        SourceFixture("retention-2026", "orion-retention-2026.docx", _retention_docx()),
        SourceFixture("orientation", "orion-harmonic-beacon.pptx", _orientation_pptx()),
        SourceFixture(
            "quarterly-actual",
            "quarterly-actual.tsv",
            b"Quarter\tActual Revenue\nQ1\t12\nQ2\t15\nQ3\t18\nQ4\t21\n",
        ),
        SourceFixture(
            "quarterly-forecast", "quarterly-forecast.xlsx", _forecast_xlsx()
        ),
        SourceFixture(
            "vendor-register",
            "vendor-register.json",
            '{"lead":"Zorya Ilyin — aprobación del proveedor VND-R4X7"}'.encode(),
        ),
        SourceFixture("maintenance", "maintenance.log.txt", maintenance),
        SourceFixture("maintenance-copy", "maintenance-copy.txt", maintenance),
        SourceFixture(
            "maintenance-version", "maintenance-revision.log.txt", _logbook("HMX-4531")
        ),
        SourceFixture("scanned-manual", "scanned-manual.pdf", _scanned_pdf()),
        SourceFixture(
            "unrelated",
            "moss-habitat.txt",
            b"Mycology inventory. River moss needs shaded limestone and sustained humidity.",
        ),
    )
