"""Local development storage boundary for original uploaded files.

Supabase Storage is not configured in this phase. This service preserves originals
behind a generated storage key without exposing local paths through the API.
"""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from core.settings import get_settings
from document_processing.parser import validate_document_bytes


@dataclass(frozen=True)
class StoredDocument:
    document_id: str
    original_name: str
    path: Path
    storage_key: str
    mime_type: str
    size: int
    sha256: str


def _safe_component(value: str, label: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", value).strip("._")
    if not cleaned:
        raise ValueError(f"{label} is invalid.")
    return cleaned[:160]


def store_document(case_id: str, original_name: str, content: bytes) -> StoredDocument:
    if not original_name or Path(original_name).name != original_name:
        raise ValueError("Document filename is invalid.")
    safe_case_id = _safe_component(case_id, "Case ID")
    safe_name = _safe_component(original_name, "Document filename")
    validate_document_bytes(safe_name, content)
    settings = get_settings()
    document_id = str(uuid.uuid4())
    case_root = settings.local_upload_root / safe_case_id
    case_root.mkdir(parents=True, exist_ok=True)
    stored_name = f"{document_id}-{safe_name}"
    destination = case_root / stored_name
    with tempfile.NamedTemporaryFile(dir=case_root, delete=False) as temporary:
        temporary.write(content)
        temp_name = temporary.name
    os.replace(temp_name, destination)
    return StoredDocument(
        document_id=document_id,
        original_name=safe_name,
        path=destination,
        storage_key=f"{safe_case_id}/{stored_name}",
        mime_type=mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )


def resolve_storage_key(storage_key: str) -> Path:
    """Resolve an internal key while preventing traversal outside upload storage."""
    root = get_settings().local_upload_root.resolve()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Stored document key escapes the upload root")
    if not candidate.is_file():
        raise ValueError("Stored document is unavailable")
    return candidate
