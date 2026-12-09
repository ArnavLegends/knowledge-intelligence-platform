"""Tests for document parsers."""

import io

import pytest

from app.core.exceptions import DocumentParseError
from app.services.documents.parsers.csv_tsv import CsvTsvParser
from app.services.documents.parsers.docx import DocxParser
from app.services.documents.parsers.json_parser import JsonParser
from app.services.documents.parsers.md import MarkdownParser
from app.services.documents.parsers.pdf import PdfParser
from app.services.documents.parsers.pptx import PptxParser
from app.services.documents.parsers.registry import build_default_registry
from app.services.documents.parsers.txt import TxtParser
from app.services.documents.parsers.xlsx import XlsxParser


def test_markdown_parser():
    parser = MarkdownParser()
    content = b"# Hello Markdown\n\nThis is a test."
    result = parser.parse("test.md", content)

    assert result.media_type == "text/markdown"
    assert "Hello Markdown" in result.text
    assert result.metadata["parser"] == "markdown"
    assert result.metadata["filename"] == "test.md"


def test_markdown_parser_invalid_utf8():
    parser = MarkdownParser()
    content = b"\xff\xfe"
    with pytest.raises(DocumentParseError, match="decoded as UTF-8"):
        parser.parse("test.md", content)


def test_pdf_parser():
    # pypdf test document creation
    try:
        from pypdf import PdfWriter
    except ImportError:
        pytest.skip("pypdf not installed")

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    # Adding text to a PDF programmatically without external fonts is complex in pypdf,
    # so we test metadata extraction and parser initialization only.
    writer.add_metadata({"/Title": "Test PDF", "/Author": "Test Author"})

    buf = io.BytesIO()
    writer.write(buf)
    content = buf.getvalue()

    parser = PdfParser()
    result = parser.parse("test.pdf", content)

    assert result.media_type == "application/pdf"
    assert result.metadata["parser"] == "pdf"
    assert result.metadata["filename"] == "test.pdf"
    assert result.metadata["pages"] == 1
    assert result.metadata["title"] == "Test PDF"
    assert result.metadata["author"] == "Test Author"
    # Text will be empty because we just added a blank page
    assert result.text == ""


def test_pdf_parser_invalid():
    parser = PdfParser()
    with pytest.raises(DocumentParseError, match="Could not read PDF"):
        parser.parse("test.pdf", b"not a pdf")


def test_docx_parser():
    try:
        import docx
    except ImportError:
        pytest.skip("python-docx not installed")

    doc = docx.Document()
    doc.core_properties.title = "Test DOCX"
    doc.core_properties.author = "Test Author"
    doc.add_paragraph("Hello DOCX")
    doc.add_paragraph("This is a test.")

    buf = io.BytesIO()
    doc.save(buf)
    content = buf.getvalue()

    parser = DocxParser()
    result = parser.parse("test.docx", content)

    assert (
        result.media_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert "Hello DOCX\n\nThis is a test." in result.text
    assert result.metadata["parser"] == "docx"
    assert result.metadata["filename"] == "test.docx"
    assert result.metadata["title"] == "Test DOCX"
    assert result.metadata["author"] == "Test Author"


def test_docx_parser_invalid():
    parser = DocxParser()
    with pytest.raises(DocumentParseError, match="Could not read DOCX"):
        parser.parse("test.docx", b"not a docx")


def test_registry_selects_correct_parsers():
    registry = build_default_registry()

    assert registry.select("test.md").name == "markdown"
    assert registry.select("test.markdown").name == "markdown"
    assert registry.select("test.pdf").name == "pdf"
    assert registry.select("test.docx").name == "docx"
    assert registry.select("test.txt").name == "txt"

    # Test by media type
    assert (
        registry.select("test.unknown", media_type="text/markdown").name == "markdown"
    )
    assert registry.select("test.unknown", media_type="application/pdf").name == "pdf"


def _pdf_fixture(password=None, *, restricted=False, scanned_page=False):
    from pypdf import PdfWriter
    from pypdf.constants import UserAccessPermissions
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=72, height=72)
    fonts = DictionaryObject(
        {
            NameObject("/F1"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
        }
    )
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    text_stream = DecodedStreamObject()
    text_stream.set_data(b"BT /F1 12 Tf 10 20 Td (Quarterly revenue) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(text_stream)
    if scanned_page:
        page = writer.add_blank_page(width=72, height=72)
        image_stream = DecodedStreamObject()
        image_stream.set_data(
            b"q 20 0 0 20 0 0 cm BI /W 1 /H 1 /BPC 8 /CS /G ID \x00 EI Q"
        )
        page[NameObject("/Contents")] = writer._add_object(image_stream)
    if password is not None:
        permissions = UserAccessPermissions(-4)
        if restricted:
            permissions &= ~UserAccessPermissions.EXTRACT
        writer.encrypt(password, "owner-secret", permissions_flag=permissions)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_empty_password_pdf_preserves_page_locator():
    result = PdfParser().parse("report.pdf", _pdf_fixture(""))
    assert result.text == "Quarterly revenue"
    assert result.metadata["encryption"] == "empty_user_password"
    assert result.metadata["completeness"] == "complete"
    assert result.source_spans == [(0, 17, {"page": 1})]


@pytest.mark.parametrize("attempt", (None, "incorrect"))
def test_pdf_needs_correct_opening_password(attempt):
    content = _pdf_fixture("authorized")
    options = {"password": attempt} if attempt is not None else {}
    with pytest.raises(DocumentParseError) as error:
        PdfParser().parse("report.pdf", content, **options)
    assert error.value.code == "pdf_password_required"
    assert PdfParser().parse("report.pdf", content, password="authorized").text == (
        "Quarterly revenue"
    )


def test_pdf_honors_extraction_restriction():
    content = _pdf_fixture("", restricted=True)
    with pytest.raises(DocumentParseError) as error:
        PdfParser().parse("report.pdf", content)
    assert error.value.code == "pdf_extraction_restricted"


def test_pdf_distinguishes_unsupported_encryption_from_corruption():
    # Keep the byte length stable so the xref table is unchanged.
    content = _pdf_fixture("").replace(b"/Filter /Standard", b"/Filter /Unknownx")
    with pytest.raises(DocumentParseError, match="unsupported encryption") as error:
        PdfParser().parse("report.pdf", content)
    assert error.value.code == "pdf_encryption_unsupported"


def test_pdf_reports_mixed_text_and_scanned_pages():
    result = PdfParser().parse("report.pdf", _pdf_fixture(scanned_page=True))
    assert result.metadata["completeness"] == "partial"
    assert result.metadata["scanned_pages"] == 1
    assert result.metadata["text_pages"] == 1
    assert "OCR" in result.metadata["warnings"]


def test_pdf_cancellation_stops_extraction():
    with pytest.raises(DocumentParseError) as error:
        PdfParser().parse("report.pdf", _pdf_fixture(), is_cancelled=lambda: True)
    assert error.value.code == "document_parse_cancelled"


def test_pdf_ocr_records_page_confidence_and_progress(monkeypatch):
    from pypdf import PdfReader

    from app.services.documents.parsers import ocr

    def run_tool(args, data=None):
        if "--list-langs" in args:
            return b"List of available languages (1):\neng\n"
        if "-singlefile" in args:
            assert len(PdfReader(io.BytesIO(data)).pages) == 1
            return b"P5\n1 1\n255\n\x00"
        assert data.startswith(b"P5")
        return (
            b"level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tconf\ttext\n"
            b"5\t1\t1\t1\t1\t1\t60.0\tScanned\n"
            b"5\t1\t1\t1\t1\t2\t62.0\tforecast\n"
        )

    monkeypatch.setattr(ocr.shutil, "which", lambda binary: binary)
    monkeypatch.setattr(ocr, "_run", run_tool)
    progress = []
    result = PdfParser().parse(
        "report.pdf",
        _pdf_fixture(scanned_page=True),
        ocr=True,
        on_progress=lambda completed, total: progress.append((completed, total)),
    )
    assert result.text == "Quarterly revenue\n\nScanned forecast"
    assert result.source_spans[1][2] == {
        "page": 2,
        "extraction": "ocr",
        "ocr_confidence": 61,
    }
    assert "low recognition confidence" in result.metadata["warnings"]
    assert progress == [(0, 2), (1, 2), (2, 2)]


def test_docx_extracts_ordered_body_and_nested_table_with_section_locators():
    from docx import Document

    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Department header"
    doc.sections[0].footer.paragraphs[0].text = "Department footer"
    doc.add_heading("Budget review", level=1)
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    cell.text = "Budget table"
    cell.add_table(rows=1, cols=1).cell(0, 0).text = "Nested forecast"
    doc.add_paragraph("Final decision", style="List Bullet")
    output = io.BytesIO()
    doc.save(output)

    result = DocxParser().parse("report.docx", output.getvalue())
    assert result.text.split("\n\n") == [
        "Department header",
        "Budget review",
        "Budget table",
        "Nested forecast",
        "Final decision",
        "Department footer",
    ]
    assert all(locator["section"] == 1 for _, _, locator in result.source_spans)
    assert result.metadata["completeness"] == "complete"


def test_pptx_extracts_grouped_shapes_without_disabled_notes():
    from pptx import Presentation
    from pptx.util import Inches

    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    shapes = slide.shapes.add_group_shape().shapes
    textbox = shapes.add_textbox(Inches(1), Inches(1), Inches(1), Inches(1))
    textbox.text = "Grouped forecast"
    slide.notes_slide.notes_text_frame.text = "Private speaker notes"
    output = io.BytesIO()
    doc.save(output)

    result = PptxParser().parse("report.pptx", output.getvalue(), include_notes=False)
    assert "Grouped forecast" in result.text
    assert "Private speaker notes" not in result.text
    assert result.source_spans[0][2] == {"slide": 1}
    assert (
        "Private speaker notes"
        in PptxParser().parse("report.pptx", output.getvalue()).text
    )


def test_office_file_with_wrong_extension_gets_specific_recovery():
    from docx import Document

    output = io.BytesIO()
    Document().save(output)
    with pytest.raises(DocumentParseError, match="DOCX") as error:
        XlsxParser().parse("report.xlsx", output.getvalue())
    assert error.value.code == "office_extension_mismatch"


def _ole_fixture(*streams):
    from struct import pack_into

    header = bytearray(512)
    header[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    pack_into("<4H", header, 24, 0x3E, 3, 0xFFFE, 9)
    pack_into("<II", header, 44, 1, 1)
    pack_into("<II", header, 68, 0xFFFFFFFE, 0)
    pack_into("<109I", header, 76, 0, *([0xFFFFFFFF] * 108))
    fat = bytearray(b"\xff" * 512)
    pack_into("<2I", fat, 0, 0xFFFFFFFD, 0xFFFFFFFE)
    directory = bytearray(512)
    for index, name in enumerate(("Root Entry", *streams)):
        offset = index * 128
        encoded = (name + "\x00").encode("utf-16-le")
        directory[offset : offset + len(encoded)] = encoded
        pack_into("<HB", directory, offset + 64, len(encoded), 5 if index == 0 else 2)
    return bytes(header + fat + directory)


@pytest.mark.parametrize(
    ("streams", "code", "reason"),
    (
        (("Workbook",), "office_legacy_format", "legacy XLS"),
        (("EncryptedPackage", "EncryptionInfo"), "office_encrypted", "encrypted"),
        (("UnknownStream",), "office_unsupported_variant", "unsupported"),
    ),
)
def test_office_classifies_non_zip_compound_files(streams, code, reason):
    with pytest.raises(DocumentParseError, match=reason) as error:
        XlsxParser().parse("report.xlsx", _ole_fixture(*streams))
    assert error.value.code == code
    assert "save" in str(error.value)


def test_office_distinguishes_malformed_zip_and_safety_limit():
    from zipfile import ZipFile

    with pytest.raises(DocumentParseError, match="malformed") as malformed:
        XlsxParser().parse("report.xlsx", b"PK\x03\x04invalid")
    assert malformed.value.code == "office_malformed_archive"

    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for index in range(4097):
            archive.writestr(str(index), "")
    with pytest.raises(DocumentParseError, match="limits") as oversized:
        XlsxParser().parse("report.xlsx", output.getvalue())
    assert oversized.value.code == "office_archive_limit"


def test_extraction_discloses_xlsx_limits_and_uncached_formulas():
    from openpyxl import Workbook

    doc = Workbook()
    sheet = doc.active
    sheet.title = "Budget"
    sheet["A1"] = "Forecast"
    sheet["B1"] = "=6+6"
    sheet["A2001"] = "Outside row limit"
    sheet["AY1"] = "Outside column limit"
    doc.create_sheet("Other")["A2"] = "Second sheet value"
    output = io.BytesIO()
    doc.save(output)

    result = XlsxParser().parse("report.xlsx", output.getvalue())
    assert "Second sheet value" in result.text
    assert "Outside" not in result.text
    assert result.metadata["completeness"] == "partial"
    assert result.metadata["uncached_formula_cells"] == 1
    assert result.metadata["truncated"] == 1
    assert {"sheet": "Other", "row": 2} in [span[2] for span in result.source_spans]


def test_csv_detects_bom_and_delimiter_and_reports_ragged_row():
    content = "Quarter;Revenue\r\nQ1;12\r\nQ2\r\n".encode("utf-16")
    result = CsvTsvParser().parse("report.csv", content)
    assert "Quarter=Q1 | Revenue=12" in result.text
    assert result.metadata["delimiter"] == ";"
    assert result.metadata["malformed_rows"] == 1
    assert result.metadata["completeness"] == "partial"


def test_csv_rejects_invalid_quoted_field_with_line_number():
    with pytest.raises(DocumentParseError, match="line 2"):
        CsvTsvParser().parse("report.csv", b'x,y\na,"unclosed\n')


def test_csv_reports_large_input_sampled_to_exact_row_limit():
    result = CsvTsvParser().parse("report.csv", b"metric\n" + b"value\n" * 5001)
    assert result.metadata["row_count"] == 5000
    assert result.metadata["truncated"] == 1
    assert result.metadata["completeness"] == "partial"


def test_json_discloses_entry_limit_and_retains_value_paths():
    result = JsonParser().parse("report.json", b"[" + b"1," * 5000 + b"2]")
    assert result.metadata["entry_count"] == 5000
    assert result.metadata["truncated"] == 1
    assert result.metadata["completeness"] == "partial"
    assert result.source_spans[0] == (0, 7, {"path": "$[0]"})


def test_json_rejects_nonfinite_values_without_echoing_document():
    with pytest.raises(DocumentParseError, match="Invalid JSON") as error:
        JsonParser().parse("report.json", b'{"private": NaN}')
    assert "private" not in str(error.value)


@pytest.mark.parametrize("parser", (TxtParser(), MarkdownParser()))
def test_text_parser_attaches_locators_to_normalized_newlines(parser):
    result = parser.parse("report" + parser.extensions[0], b"First\r\nSecond")
    assert result.text == "First\nSecond"
    assert result.metadata["completeness"] == "complete"
    assert result.source_spans == [(0, 12, {"line": 1, "line_end": 2})]
