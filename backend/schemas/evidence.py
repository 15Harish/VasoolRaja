"""Typed claim-to-evidence relationships for the seventh Update 1.1 agent set."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from schemas.contract_intelligence import ContractFinding
from schemas.document_intelligence import DocumentFinding
from schemas.payment_reconciliation import PaymentFinding


class EvidenceRelation(str, Enum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"


class EvidenceStrength(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class ClaimEvidenceStatus(str, Enum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    CONFLICTING = "conflicting"
    AMBIGUOUS = "ambiguous"
    MISSING_EVIDENCE = "missing_evidence"


class EvidenceLink(BaseModel):
    evidence_id: str
    relation: EvidenceRelation
    document_id: str
    document_name: str
    page: int | None = None
    row: int | None = None
    source_agent: str
    extracted_text: str
    reason: str
    confidence: float = Field(ge=0, le=1)


class EvidenceClaim(BaseModel):
    claim_id: str
    claim: str
    subject: str
    source_agent: str
    status: ClaimEvidenceStatus
    supporting_evidence: list[EvidenceLink] = Field(default_factory=list)
    contradicting_evidence: list[EvidenceLink] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    evidence_strength: EvidenceStrength
    support_score: float = Field(ge=0, le=1)
    contradiction_score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    reasoning: str


class EvidenceStatistics(BaseModel):
    total_claims: int
    supported_claims: int
    contradicted_claims: int
    conflicting_claims: int
    ambiguous_claims: int
    missing_evidence_claims: int
    supporting_links: int
    contradicting_links: int
    cross_document_claims: int
    average_support_score: float = Field(ge=0, le=1)
    average_contradiction_score: float = Field(ge=0, le=1)
    source_distribution: dict[str, int] = Field(default_factory=dict)


class EvidenceAgentInput(BaseModel):
    case_id: str
    document_findings: list[DocumentFinding] = Field(default_factory=list)
    payment_finding: PaymentFinding | None = None
    contract_finding: ContractFinding | None = None


class EvidenceFinding(BaseModel):
    agent_name: str = "evidence"
    case_id: str
    status: str
    summary: str
    findings: list[EvidenceClaim] = Field(default_factory=list)
    statistics: EvidenceStatistics
    evidence: list[EvidenceLink] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    requires_review: bool
    reasoning_provider: str = "deterministic_cross_reference"
    agent_version: str = "evidence-agent-v1.1"


class GeminiClaimReasoning(BaseModel):
    claim_id: str
    explanation: str = Field(min_length=1, max_length=600)
    confidence: float = Field(ge=0, le=1)


class GeminiEvidenceReasoning(BaseModel):
    assessments: list[GeminiClaimReasoning] = Field(default_factory=list)
