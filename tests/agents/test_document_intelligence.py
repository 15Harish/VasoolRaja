from pathlib import Path
import pytest
from PIL import Image, ImageDraw, ImageFont

from agents.document_intelligence import DocumentIntelligenceAgent
from document_processing import parser
from document_processing.parser import ocr_engine_status
from schemas.document_intelligence import DocumentKind


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RECOVEROS_TEXT = PROJECT_ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"


def fields_by_name(finding):
    return {field.name: field.value for field in finding.fields}


def test_extracts_text_invoice_with_verbatim_page_citations():
    source = RECOVEROS_TEXT / "REC-2001" / "invoice.pdf.txt"
    finding = DocumentIntelligenceAgent().analyze("REC-2001", source, "invoice-2001")
    fields = fields_by_name(finding)

    assert finding.document_type == DocumentKind.INVOICE
    assert fields["invoice_number"] == "INV-20011"
    assert fields["seller"] == "ABC Components Pvt Ltd"
    assert fields["total_amount"] == "₹11,80,000"
    assert not finding.missing_fields
    raw = source.read_text(encoding="utf-8")
    assert all(citation.page == 1 and citation.extracted_text in raw for citation in finding.evidence)


def test_extracts_selectable_pdf_via_the_fallback_when_pymupdf_is_unavailable(tmp_path, monkeypatch):
    import fitz

    source = tmp_path / "invoice.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Invoice Number: INV-2026-7300\nTotal Amount: INR 92,630")
        pdf.save(source)
    monkeypatch.setattr(parser, "_parse_pdf_with_pymupdf", lambda _path: None)
    finding = DocumentIntelligenceAgent().analyze("REC-1001", source, "invoice-1001")
    fields = fields_by_name(finding)

    assert finding.extraction_status == "completed"
    assert finding.document_type == DocumentKind.INVOICE
    assert finding.extraction_method.value == "pdf_text"
    assert fields["invoice_number"] == "INV-2026-7300"
    assert fields["total_amount"] == "INR 92,630"
    assert "invoice_date" in finding.missing_fields


def test_extracts_invoice_json_without_inventing_missing_fields(tmp_path):
    source = tmp_path / "invoice.json"
    source.write_text(
        '{"invoice_id":"INV-2026-001","customer_name":"Apex Technologies Pvt Ltd","total_amount":150000.0}',
        encoding="utf-8",
    )
    finding = DocumentIntelligenceAgent().analyze("case_001", source, "invoice-json")
    fields = fields_by_name(finding)

    assert finding.document_type == DocumentKind.INVOICE
    assert fields["invoice_number"] == "INV-2026-001"
    assert fields["buyer"] == "Apex Technologies Pvt Ltd"
    assert fields["total_amount"] == "150000.0"
    assert "po_number" not in fields


def test_classifies_and_extracts_email_headers():
    source = RECOVEROS_TEXT / "REC-2001" / "communications" / "email_01.txt"
    finding = DocumentIntelligenceAgent().analyze("REC-2001", source, "email-2001")
    fields = fields_by_name(finding)

    assert finding.document_type == DocumentKind.COMMUNICATION
    assert fields["sender"] == "accounts@xyzmanufacturing.com"
    assert fields["recipient"] == "receivables@abccomponents.com"
    assert fields["subject"] == "RE: Invoice INV-20011"


@pytest.mark.skipif(
    not ocr_engine_status()["available"],
    reason="Tesseract is not installed",
)
def test_extracts_text_from_a_scanned_image_with_ocr(tmp_path: Path):
    source = tmp_path / "invoice-scan.png"
    image = Image.new("RGB", (1200, 320), "white")
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 42)
    ImageDraw.Draw(image).text(
        (30, 30),
        "Invoice Number: OCR-123\nInvoice Date: 01 August 2026\nSeller: OCR Seller\nBuyer: OCR Buyer\nTotal Amount: INR 500",
        fill="black",
        font=font,
        spacing=14,
    )
    image.save(source)

    finding = DocumentIntelligenceAgent().analyze("ocr-case", source, "ocr-invoice")
    fields = fields_by_name(finding)

    assert finding.extraction_status == "completed"
    assert finding.extraction_method.value == "ocr"
    assert fields["invoice_number"] == "OCR-123"
    assert fields["total_amount"] == "INR 500"
    assert finding.ocr_confidence is not None
    assert all(item.evidence_id and item.page == 1 for item in finding.evidence)
    assert all(item.extraction_method.value == "ocr" for item in finding.evidence)


@pytest.mark.skipif(
    not ocr_engine_status()["available"],
    reason="Tesseract is not installed",
)
def test_extracts_text_from_an_image_only_pdf_with_ocr(tmp_path: Path):
    source = tmp_path / "invoice-scan.pdf"
    image = Image.new("RGB", (1200, 320), "white")
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 42)
    ImageDraw.Draw(image).text(
        (30, 30),
        "Invoice Number: PDF-OCR-7\nInvoice Date: 01 August 2026\nSeller: Scan Seller\nBuyer: Scan Buyer\nTotal Amount: INR 700",
        fill="black",
        font=font,
        spacing=14,
    )
    image.save(source, "PDF", resolution=200.0)

    finding = DocumentIntelligenceAgent().analyze("ocr-pdf-case", source, "ocr-pdf")
    fields = fields_by_name(finding)

    assert finding.extraction_status == "completed"
    assert finding.extraction_method.value == "ocr"
    assert fields["invoice_number"] == "PDF-OCR-7"
    assert fields["total_amount"] == "INR 700"
    assert finding.evidence
    assert all(item.evidence_id and item.page == 1 for item in finding.evidence)
    assert all(item.extraction_method.value == "ocr" for item in finding.evidence)


@pytest.mark.skipif(
    not ocr_engine_status()["available"],
    reason="Tesseract is not installed",
)
def test_ocr_tries_rotated_orientations_without_inventing_values(tmp_path: Path):
    source = tmp_path / "rotated-invoice.png"
    image = Image.new("RGB", (1200, 320), "white")
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 42)
    ImageDraw.Draw(image).text(
        (30, 30),
        "Invoice Number: ROT-9\nInvoice Date: 01 August 2026\nSeller: Rotate Seller\nBuyer: Rotate Buyer\nTotal Amount: INR 900",
        fill="black",
        font=font,
        spacing=14,
    )
    image.rotate(90, expand=True).save(source)

    finding = DocumentIntelligenceAgent().analyze("rotated-case", source, "rotated")
    fields = fields_by_name(finding)

    assert finding.extraction_status == "completed"
    assert fields["invoice_number"] == "ROT-9"
    assert fields["total_amount"] == "INR 900"


@pytest.mark.skipif(not ocr_engine_status()["available"], reason="Tesseract is not installed")
def test_archived_rec_2020_scans_preserve_ocr_quality_and_evidence():
    root = RECOVEROS_TEXT / "REC-2020"
    findings = [
        DocumentIntelligenceAgent().analyze("REC-2020", source, source.name)
        for source in sorted(root.glob("invoice_scanned*.pdf"))
    ]

    assert [item.extraction_status for item in findings] == ["completed", "partial", "completed"]
    assert all(item.ocr_attempted and item.ocr_confidence is not None for item in findings)
    assert all(item.evidence for item in findings)
    assert all(
        citation.evidence_id and citation.page == 1 and citation.extraction_method.value == "ocr"
        for finding in findings for citation in finding.evidence
    )


def test_retains_a_contradictory_customer_statement_as_verbatim_evidence():
    source = RECOVEROS_TEXT / "REC-2002" / "communications" / "email_01.txt"
    finding = DocumentIntelligenceAgent().analyze("REC-2002", source, "email-2002")

    claims = [field.value for field in finding.fields if field.name == "customer_claim"]
    assert claims
    assert any("price revision" in claim.casefold() for claim in claims)
    assert all(citation.extracted_text in source.read_text(encoding="utf-8") for citation in finding.evidence)
