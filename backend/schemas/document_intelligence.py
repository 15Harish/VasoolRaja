"""Strict contracts for the Document Intelligence Agent.

These models intentionally contain extracted evidence only. They do not contain
ground-truth labels, financial conclusions, legal conclusions, or recovery advice.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field


class DocumentKind(str, Enum):
    INVOICE = "invoice"
    CONTRACT = "contract"
    PURCHASE_ORDER = "purchase_order"
    DELIVERY_PROOF = "delivery_proof"
    CREDIT_NOTE = "credit_note"
    PAYMENT_RECORD = "payment_record"
    COMMUNICATION = "communication"
    DISPUTE_NOTICE = "dispute_notice"
    INSPECTION_REPORT = "inspection_report"
    UNKNOWN = "unknown"


class ExtractionMethod(str, Enum):
    PDF_TEXT = "pdf_text"
    TEXT_FILE = "text_file"
    CSV = "csv"
    OCR = "ocr"
    GEMINI = "gemini"
    UNAVAILABLE = "unavailable"


class EvidenceCitation(BaseModel):
    evidence_id: str
    case_id: str
    document_id: str
    document_name: str
    document_type: DocumentKind
    page: int | None = None
    section: str | None = None
    clause: str | None = None
    row: int | None = None
    location: str | None = None
    bounding_box: tuple[float, float, float, float] | None = None
    extracted_text: str
    structured_value: str | None = None
    confidence: float = Field(ge=0, le=1)
    supported_claim: str
    extraction_method: ExtractionMethod


class ExtractedField(BaseModel):
    name: str
    value: str
    confidence: float = Field(ge=0, le=1)
    evidence_id: str


class DocumentFinding(BaseModel):
    case_id: str
    document_id: str
    document_name: str
    document_type: DocumentKind
    classification_confidence: float = Field(ge=0, le=1)
    extraction_status: Literal["completed", "partial", "ocr_required", "ocr_unavailable", "failed"]
    extraction_method: ExtractionMethod
    ocr_attempted: bool = False
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    unreadable_pages: list[int] = Field(default_factory=list)
    fields: list[ExtractedField] = Field(default_factory=list)
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    security_notes: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    extraction_provider: str = "local_rules"
    warnings: list[str] = Field(default_factory=list)


class DocumentIntelligenceResult(BaseModel):
    case_id: str
    findings: list[DocumentFinding]
    agent_version: str = "document-intelligence-v1"
