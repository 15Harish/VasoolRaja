"""Typed contracts for clause-level Contract Intelligence findings."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from schemas.document_intelligence import EvidenceCitation


class ContractRuleCategory(str, Enum):
    PAYMENT_TERMS = "payment_terms"
    LATE_PAYMENT_INTEREST = "late_payment_interest"
    DELIVERY_TERMS = "delivery_terms"
    LATE_DELIVERY_CONDITIONS = "late_delivery_conditions"
    PENALTIES = "penalties"
    DEDUCTIONS = "deductions"
    DISCOUNTS = "discounts"
    QUALITY_ACCEPTANCE = "quality_acceptance"
    DISPUTE_WINDOW = "dispute_window"
    RETENTION = "retention"
    CREDIT_NOTE_CONDITIONS = "credit_note_conditions"
    WITHHOLDING_RULES = "withholding_rules"
    SLA_CONDITIONS = "sla_conditions"
    TERMINATION = "termination"
    ESCALATION = "escalation"
    ARBITRATION_RECOVERY = "arbitration_recovery"
    CONTRACT_VALIDITY = "contract_validity"


class ContractRuleStatus(str, Enum):
    SUPPORTED = "supported"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"


class ContractRule(BaseModel):
    category: ContractRuleCategory
    status: ContractRuleStatus
    interpretation: str
    structured_value: str | None = None
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    ambiguity_reason: str | None = None


class ContractFinding(BaseModel):
    case_id: str
    analysis_status: Literal["completed", "needs_review", "missing_contract", "failed"]
    contract_references: list[str] = Field(default_factory=list)
    rules: list[ContractRule]
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    missing_categories: list[ContractRuleCategory] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    security_notes: list[str] = Field(default_factory=list)
    semantic_summary: str | None = None
    reasoning_provider: str = "deterministic_clause_analysis"
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "This is an evidence-based commercial reading of the supplied documents, not definitive legal advice."
    )
    agent_version: str = "contract-intelligence-v1"


class ContractAnalysisRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1)
