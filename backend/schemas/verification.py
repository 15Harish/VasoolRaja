"""Typed cross-agent contracts for the Verification Agent."""
from __future__ import annotations

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field

from schemas.contract_intelligence import ContractFinding
from schemas.document_intelligence import DocumentFinding
from schemas.payment_reconciliation import PaymentFinding
from schemas.evidence import EvidenceFinding


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    CONFLICT_RESOLVED = "conflict_resolved"
    CONFLICT_UNRESOLVED = "conflict_unresolved"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    HUMAN_REVIEW_REQUIRED = "human_review_required"


class SourcePageSnapshot(BaseModel):
    page: int
    text: str


class VerificationSource(BaseModel):
    document_name: str
    pages: list[SourcePageSnapshot]


class VerificationInput(BaseModel):
    case_id: str
    document_findings: list[DocumentFinding] = Field(default_factory=list)
    payment_finding: PaymentFinding | None = None
    contract_finding: ContractFinding | None = None
    evidence_finding: EvidenceFinding | None = None
    sources: list[VerificationSource] = Field(default_factory=list)


class VerificationCheck(BaseModel):
    check_id: str
    subject: str
    status: VerificationStatus
    conclusion: str
    evidence_ids: list[str] = Field(default_factory=list)
    difference: Decimal | None = None
    requires_human_review: bool = False


class EvidenceAudit(BaseModel):
    total_citations: int
    valid_citations: int
    invalid_evidence_ids: list[str] = Field(default_factory=list)


class VerifiedFinancialState(BaseModel):
    invoice_principal: Decimal
    verified_payments: Decimal
    approved_credits: Decimal
    verified_contractual_deductions: Decimal
    verified_outstanding: Decimal
    calculation_formula: str = (
        "invoice_principal - verified_payments - approved_credits - verified_contractual_deductions"
    )
    is_final: bool
    basis_notes: list[str] = Field(default_factory=list)


class VerificationFinding(BaseModel):
    case_id: str
    status: VerificationStatus
    checks: list[VerificationCheck] = Field(default_factory=list)
    evidence_audit: EvidenceAudit
    financial_state: VerifiedFinancialState | None = None
    resolved_conflicts: list[str] = Field(default_factory=list)
    unresolved_conflicts: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    human_review_required: bool = False
    semantic_summary: str | None = None
    reasoning_provider: str = "deterministic_independent_verification"
    warnings: list[str] = Field(default_factory=list)
    agent_version: str = "verification-v1"
