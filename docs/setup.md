# Setup

1. Copy `.env.example` to `.env`.
2. Set `GEMINI_API_KEY` and `GEMINI_MODEL` only if you want live Gemini structured extraction. Leave both blank for deterministic offline extraction.
3. From `backend`, create a local `.venv` and install `requirements.txt`. Virtual environments contain machine-specific interpreter paths and must be recreated after moving or cloning the repository.
4. Start FastAPI with:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Use `python -m uvicorn` through the virtual environment rather than a bare `uvicorn` command; this avoids a Windows PATH dependency.

Original uploads are stored locally in `backend/var/uploads/` for this local runtime. No storage service credentials are required.

The active 16-case demo corpus uses text-backed fixtures and does not require Tesseract. Production use of scanned or image-only uploads does require a working Tesseract installation; when it is absent, the parser reports OCR as unavailable instead of fabricating text.
