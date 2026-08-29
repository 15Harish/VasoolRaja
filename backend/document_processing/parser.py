"""Safe, local document parsing with an explicit OCR fallback outcome."""
from __future__ import annotations

import csv
import io
import mimetypes
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path


SUPPORTED_SUFFIXES = {".pdf", ".txt", ".csv", ".eml", ".json", ".png", ".jpg", ".jpeg"}
MAX_DOCUMENT_BYTES = 10_000_000


@dataclass(frozen=True)
class ParsedPage:
    number: int
    text: str
    row: int | None = None


@dataclass(frozen=True)
class ParsedDocument:
    path: Path
    mime_type: str
    pages: tuple[ParsedPage, ...]
    method: str
    ocr_attempted: bool = False
    ocr_available: bool = True
    error: str | None = None


class DocumentValidationError(ValueError):
    pass


def validate_document(path: Path) -> None:
    if not path.is_file():
        raise DocumentValidationError("Document does not exist.")
    validate_document_bytes(path.name, path.read_bytes())


def validate_document_bytes(filename: str, data: bytes) -> None:
    """Validate size, extension, and lightweight file signatures before storage."""
    suffix = Path(filename).suffix.lower()
    if not filename or Path(filename).name != filename:
        raise DocumentValidationError("Document filename is invalid.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentValidationError(f"Document exceeds {MAX_DOCUMENT_BYTES} bytes.")
    if suffix not in SUPPORTED_SUFFIXES:
        raise DocumentValidationError(f"Unsupported document type: {suffix}")
    signatures = {
        ".pdf": b"%PDF-",
        ".png": b"\x89PNG\r\n\x1a\n",
    }
    expected = signatures.get(suffix)
    if expected and not data.startswith(expected):
        raise DocumentValidationError(f"Document content does not match its {suffix} extension.")
    if suffix in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
        raise DocumentValidationError("Document content does not match its JPEG extension.")
    if suffix in {".txt", ".csv", ".eml", ".json"} and b"\x00" in data[:4096]:
        raise DocumentValidationError("Text document appears to contain binary content.")


def _decode_text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _ocr_image(image_bytes: bytes) -> tuple[str | None, bool]:
    """Return OCR text and whether an OCR engine was available.

    OCR is intentionally optional: no fabricated text is returned when the local
    Tesseract binary is absent.
    """
    try:
        import pytesseract
        from PIL import Image
        configured_path = os.getenv("TESSERACT_CMD")
        candidate_paths = [configured_path] if configured_path else []
        candidate_paths.append(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        for candidate in candidate_paths:
            if candidate and Path(candidate).is_file():
                pytesseract.pytesseract.tesseract_cmd = candidate
                break
        if not shutil.which("tesseract") and not Path(getattr(pytesseract.pytesseract, "tesseract_cmd", "")).is_file():
            return None, False
        image = Image.open(io.BytesIO(image_bytes))
        primary_text = pytesseract.image_to_string(image)

        def score(text: str) -> int:
            keywords = ("invoice", "seller", "buyer", "total", "payment", "contract", "delivery")
            return sum(word in text.casefold() for word in keywords) * 10_000 + len(re.sub(r"\W", "", text))

        if score(primary_text) >= 10_000:
            return primary_text, True
        variants = [primary_text]
        for angle in (90, 180, 270):
            variants.append(pytesseract.image_to_string(image.rotate(angle, expand=True)))
        return max(variants, key=score), True
    except (ImportError, OSError, RuntimeError):
        return None, False


def _ocr_failure(path: Path, mime_type: str, image_bytes: bytes, label: str) -> ParsedDocument:
    text, available = _ocr_image(image_bytes)
    if not text:
        error = (
            f"OCR engine is unavailable for this {label}."
            if not available else f"OCR produced no readable text for this {label}."
        )
        return ParsedDocument(
            path, mime_type, (), "ocr", ocr_attempted=True,
            ocr_available=available, error=error,
        )
    return ParsedDocument(path, mime_type, (ParsedPage(1, text),), "ocr", ocr_attempted=True)


def _render_pdf_with_pdfium(path: Path) -> bytes | None:
    """Render the first page when PyMuPDF's native renderer is unavailable."""
    try:
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(str(path))
        try:
            if len(document) == 0:
                return None
            page = document[0]
            try:
                image = page.render(scale=2).to_pil()
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                return buffer.getvalue()
            finally:
                page.close()
        finally:
            document.close()
    except Exception:
        return None


def _parse_pdf_with_pymupdf(path: Path) -> ParsedDocument | None:
    """Use the mandated PyMuPDF parser first, including its render path for OCR."""
    try:
        import fitz
    except Exception:
        return None
    try:
        with fitz.open(path) as pdf:
            pages = tuple(ParsedPage(index + 1, page.get_text("text").strip()) for index, page in enumerate(pdf))
            if any(page.text for page in pages):
                return ParsedDocument(path, "application/pdf", pages, "pdf_text")
            if not pdf.page_count:
                return ParsedDocument(path, "application/pdf", (), "pdf_text", error="PDF contains no pages.")
            bitmap = pdf[0].get_pixmap(dpi=200).tobytes("png")
        return _ocr_failure(path, "application/pdf", bitmap, "image-only PDF")
    except Exception:
        # A pure-Python fallback below still gives selectable PDFs a useful path
        # when a Windows native PyMuPDF dependency is unavailable.
        return None


def _parse_pdf_with_pypdf(path: Path) -> ParsedDocument:
    """Fallback for selectable text only; PyMuPDF remains the primary parser."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        pages = tuple(
            ParsedPage(index + 1, (page.extract_text() or "").strip())
            for index, page in enumerate(reader.pages)
        )
        if any(page.text for page in pages):
            return ParsedDocument(path, "application/pdf", pages, "pdf_text")
        rendered_page = _render_pdf_with_pdfium(path)
        if rendered_page:
            return _ocr_failure(path, "application/pdf", rendered_page, "image-only PDF")
        return ParsedDocument(
            path, "application/pdf", (), "ocr", ocr_attempted=True,
            ocr_available=False,
            error="No selectable PDF text was found and the OCR rendering backend is unavailable.",
        )
    except Exception as exc:
        return ParsedDocument(path, "application/pdf", (), "pdf_text", error=f"PDF parsing failed: {exc}")


def parse_document(path: Path) -> ParsedDocument:
    validate_document(path)
    suffix = path.suffix.lower()
    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if suffix in {".txt", ".eml", ".json"}:
        return ParsedDocument(path, mime_type, (ParsedPage(1, path.read_text(encoding="utf-8", errors="replace")),), "text_file")
    if suffix == ".csv":
        raw_csv = path.read_text(encoding="utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(raw_csv)))
        if not rows:
            return ParsedDocument(path, "text/csv", (), "csv")
        physical_lines = raw_csv.splitlines()
        headers = physical_lines[0] if physical_lines else ""
        pages = tuple(
            ParsedPage(
                1,
                f"{headers}\n{physical_lines[index - 1] if index - 1 < len(physical_lines) else ','.join(row)}",
                row=index,
            )
            for index, row in enumerate(rows[1:], start=2)
        )
        return ParsedDocument(path, "text/csv", pages, "csv")
    if suffix == ".pdf":
        pymupdf_result = _parse_pdf_with_pymupdf(path)
        return pymupdf_result or _parse_pdf_with_pypdf(path)
    image_bytes = path.read_bytes()
    return _ocr_failure(path, mime_type, image_bytes, "image document")
