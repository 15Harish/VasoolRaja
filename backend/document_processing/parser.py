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
PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ParsedPage:
    number: int
    text: str
    row: int | None = None
    confidence: float | None = None
    method: str | None = None


@dataclass(frozen=True)
class ParsedDocument:
    path: Path
    mime_type: str
    pages: tuple[ParsedPage, ...]
    method: str
    ocr_attempted: bool = False
    ocr_available: bool = True
    unreadable_pages: tuple[int, ...] = ()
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


def _configured_tesseract_path() -> Path | None:
    """Resolve the configured/local Tesseract executable without guessing success."""
    configured = os.getenv("TESSERACT_CMD")
    candidates = [Path(configured)] if configured else []
    candidates.append(Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"))
    candidates.append(PROJECT_ROOT / ".tools" / "Tesseract-OCR" / "tesseract.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    discovered = shutil.which("tesseract")
    return Path(discovered) if discovered else None


def ocr_engine_status() -> dict[str, str | bool | None]:
    """Return a safe, non-secret readiness check used by setup diagnostics/API."""
    path = _configured_tesseract_path()
    try:
        import pytesseract  # noqa: F401
        python_dependency = True
    except ImportError:
        python_dependency = False
    return {
        "available": bool(path and python_dependency),
        "python_dependency": python_dependency,
        "executable": str(path) if path else None,
    }


def _ocr_image(image_bytes: bytes) -> tuple[str | None, bool, float | None]:
    """Return OCR text, engine availability, and mean word confidence.

    OCR is local and bounded to four orientations. Empty output is rejected and
    no text is fabricated when either pytesseract or the Tesseract binary is absent.
    """
    try:
        import pytesseract
        from PIL import Image
        from pytesseract import Output

        executable = _configured_tesseract_path()
        if executable is None:
            return None, False, None
        pytesseract.pytesseract.tesseract_cmd = str(executable)
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")

        def recognise(candidate):
            data = pytesseract.image_to_data(candidate, output_type=Output.DICT, config="--psm 6")
            lines: dict[tuple[int, int, int], list[str]] = {}
            confidences: list[float] = []
            for index, token in enumerate(data.get("text", [])):
                word = str(token).strip()
                if not word:
                    continue
                key = (
                    int(data["block_num"][index]),
                    int(data["par_num"][index]),
                    int(data["line_num"][index]),
                )
                lines.setdefault(key, []).append(word)
                try:
                    value = float(data["conf"][index])
                except (TypeError, ValueError):
                    value = -1
                if value >= 0:
                    confidences.append(value)
            text = "\n".join(" ".join(words) for words in lines.values()).strip()
            confidence = round(sum(confidences) / len(confidences) / 100, 4) if confidences else None
            return text, confidence

        def score(result: tuple[str, float | None]) -> float:
            text, confidence = result
            keywords = ("invoice", "seller", "buyer", "total", "payment", "contract", "delivery")
            return (
                sum(word in text.casefold() for word in keywords) * 10_000
                + len(re.sub(r"\W", "", text))
                + (confidence or 0)
            )

        variants = [recognise(image)]
        if score(variants[0]) < 10_000:
            variants.extend(recognise(image.rotate(angle, expand=True)) for angle in (90, 180, 270))
        text, confidence = max(variants, key=score)
        return (text or None), True, confidence
    except (ImportError, OSError, RuntimeError):
        return None, False, None


def _ocr_document(
    path: Path,
    mime_type: str,
    rendered_pages: list[tuple[int, bytes]],
    label: str,
) -> ParsedDocument:
    pages: list[ParsedPage] = []
    unreadable: list[int] = []
    available = True
    for page_number, image_bytes in rendered_pages:
        text, page_available, confidence = _ocr_image(image_bytes)
        available = available and page_available
        if text:
            pages.append(ParsedPage(page_number, text, confidence=confidence, method="ocr"))
        else:
            unreadable.append(page_number)
    if pages:
        return ParsedDocument(
            path,
            mime_type,
            tuple(pages),
            "ocr",
            ocr_attempted=True,
            ocr_available=available,
            unreadable_pages=tuple(unreadable),
        )
    error = (
        f"OCR engine is unavailable for this {label}."
        if not available else f"OCR produced no readable text for this {label}."
    )
    return ParsedDocument(
        path, mime_type, (), "ocr", ocr_attempted=True,
        ocr_available=available, unreadable_pages=tuple(unreadable), error=error,
    )


def _render_pdf_with_pdfium(path: Path) -> list[tuple[int, bytes]]:
    """Render every page when PyMuPDF's native renderer is unavailable."""
    try:
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(str(path))
        try:
            rendered = []
            for index in range(len(document)):
                page = document[index]
                try:
                    image = page.render(scale=2).to_pil()
                    buffer = io.BytesIO()
                    image.save(buffer, format="PNG")
                    rendered.append((index + 1, buffer.getvalue()))
                finally:
                    page.close()
            return rendered
        finally:
            document.close()
    except Exception:
        return []


def _parse_pdf_with_pymupdf(path: Path) -> ParsedDocument | None:
    """Use the mandated PyMuPDF parser first, including its render path for OCR."""
    try:
        import fitz
    except Exception:
        return None
    try:
        with fitz.open(path) as pdf:
            pages: list[ParsedPage] = []
            rendered: list[tuple[int, bytes]] = []
            for index, page in enumerate(pdf):
                text = page.get_text("text").strip()
                if text:
                    pages.append(ParsedPage(index + 1, text, method="pdf_text"))
                else:
                    rendered.append((index + 1, page.get_pixmap(dpi=250).tobytes("png")))
            if pages and not rendered:
                return ParsedDocument(path, "application/pdf", tuple(pages), "pdf_text")
            if not pdf.page_count:
                return ParsedDocument(path, "application/pdf", (), "pdf_text", error="PDF contains no pages.")
        ocr = _ocr_document(path, "application/pdf", rendered, "image-only PDF")
        if not pages:
            return ocr
        return ParsedDocument(
            path,
            "application/pdf",
            tuple(sorted([*pages, *ocr.pages], key=lambda item: item.number)),
            "ocr" if ocr.pages else "pdf_text",
            ocr_attempted=True,
            ocr_available=ocr.ocr_available,
            unreadable_pages=ocr.unreadable_pages,
        )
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
            ParsedPage(index + 1, (page.extract_text() or "").strip(), method="pdf_text")
            for index, page in enumerate(reader.pages)
        )
        if any(page.text for page in pages):
            return ParsedDocument(path, "application/pdf", pages, "pdf_text")
        rendered_pages = _render_pdf_with_pdfium(path)
        if rendered_pages:
            return _ocr_document(path, "application/pdf", rendered_pages, "image-only PDF")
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
        return ParsedDocument(path, mime_type, (ParsedPage(1, path.read_text(encoding="utf-8", errors="replace"), method="text_file"),), "text_file")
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
                method="csv",
            )
            for index, row in enumerate(rows[1:], start=2)
        )
        return ParsedDocument(path, "text/csv", pages, "csv")
    if suffix == ".pdf":
        pymupdf_result = _parse_pdf_with_pymupdf(path)
        return pymupdf_result or _parse_pdf_with_pypdf(path)
    image_bytes = path.read_bytes()
    return _ocr_document(path, mime_type, [(1, image_bytes)], "image document")
