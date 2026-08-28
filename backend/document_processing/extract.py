from pathlib import Path
def extract_text(path: Path) -> str:
    """Extract PDF text with PyMuPDF; callers may route image-only documents to an OCR provider."""
    if path.suffix.lower()=='.txt': return path.read_text(encoding='utf-8',errors='replace')
    if path.suffix.lower()=='.pdf':
        import fitz
        with fitz.open(path) as pdf: return '\n'.join(page.get_text() for page in pdf)
    return ''
