"""Typed contracts for the Payment Reconciliation Agent."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from schemas.document_intelligence import EvidenceCitation


class PaymentDecision(str, Enum):
    VERIFIED = "verified"
    UNMATCHED = "unmatched"
    AMBIGUOUS = "ambiguous"
    FAILED = "failed"
    PENDING = "pending"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"


class CreditDecision(str, Enum):
    APPLIED = "applied"
    PENDING = "pending"
    REJECTED = "rejected"
    UNVERIFIED = "unverified"
    UNMATCHED = "unmatched"
    DUPLICATE = "duplicate"


class PaymentRecord(BaseModel):
    payment_id: str
    amount: Decimal = Field(ge=0)
    payment_date: date | None = None
    invoice_reference: str | None = None
    bank_reference: str | None = None
    status: str
    source_document_id: str
    source_document_name: str
    source_row: int | None = None
    raw_text: str


class CreditRecord(BaseModel):
    credit_id: str
    amount: Decimal = Field(ge=0)
    credit_date: date | None = None
    invoice_reference: str | None = None
    status: str
    reason: str | None = None
    source_document_id: str
    source_document_name: str
    source_row: int | None = None
    raw_text: str


class PaymentReconciliationInput(BaseModel):
    case_id: str
    invoice_number: str
    invoice_amount: Decimal = Field(ge=0)
    invoice_evidence: EvidenceCitation | None = None
    payments: list[PaymentRecord] = Field(default_factory=list)
    credits: list[CreditRecord] = Field(default_factory=list)
    known_payment_references: list[str] = Field(default_factory=list)


class PaymentDisposition(BaseModel):
    payment_id: str
    decision: PaymentDecision
    recorded_amount: Decimal
    applied_amount: Decimal
    payment_date: date | None = None
    invoice_reference: str | None = None
    bank_reference: str | None = None
    source_document_name: str | None = None
    source_row: int | None = None
    source_status: str | None = None
    match_confidence: float = Field(ge=0, le=1)
    reason: str
    evidence_ids: list[str]


class CreditDisposition(BaseModel):
    credit_id: str
    decision: CreditDecision
    recorded_amount: Decimal
    applied_amount: Decimal
    reason: str
    evidence_ids: list[str]


class PaymentFinancialSummary(BaseModel):
    invoice_amount: Decimal
    verified_payments: Decimal
    approved_credits: Decimal
    unapplied_payments: Decimal
    failed_payments: Decimal
    duplicate_payments: Decimal
    verified_outstanding: Decimal


class PaymentFinding(BaseModel):
    case_id: str
    invoice_number: str
    reconciliation_status: Literal["completed", "needs_review", "failed"]
    payments: list[PaymentDisposition] = Field(default_factory=list)
    credits: list[CreditDisposition] = Field(default_factory=list)
    financial_summary: PaymentFinancialSummary
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    semantic_summary: str | None = None
    reasoning_provider: str = "deterministic_rules"
    warnings: list[str] = Field(default_factory=list)
    calculation_formula: str = "invoice_amount - verified_payments - approved_credits"
    agent_version: str = "payment-reconciliation-v1"
