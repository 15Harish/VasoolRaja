"""Typed contracts for safe recovery recommendations and drafts."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from schemas.contract_intelligence import ContractFinding
from schemas.payment_reconciliation import PaymentFinding
from schemas.verification import VerificationFinding


class RecoveryAction(str, Enum):
    REQUEST_MISSING_DOCUMENT = "request_missing_document"
    RECONCILE_PAYMENT = "reconcile_payment"
    CORRECT_INVOICE = "correct_invoice"
    FRIENDLY_REMINDER = "friendly_reminder"
    PAYMENT_FOLLOWUP = "payment_followup"
    NEGOTIATE = "negotiate"
    DISPUTE_RESOLUTION = "dispute_resolution"
    REQUEST_PAYMENT_CONFIRMATION = "request_payment_confirmation"
    FINAL_DEMAND_PREPARATION = "final_demand_preparation"
    ESCALATION_PREPARATION = "escalation_preparation"
    HUMAN_REVIEW = "human_review"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DisputeStatus(str, Enum):
    NONE = "none"
    OPEN = "open"
    RESOLVED = "resolved"
    UNKNOWN = "unknown"


class RecoveryAttempt(BaseModel):
    action: str
    outcome: str | None = None


class RecoveryContextRequest(BaseModel):
    days_overdue: int = Field(default=0, ge=0)
    relationship_risk: RiskLevel = RiskLevel.MEDIUM
    dispute_status: DisputeStatus = DisputeStatus.UNKNOWN
    previous_attempts: list[RecoveryAttempt] = Field(default_factory=list)
    customer_communication_summary: str | None = None


class RecoveryStrategyInput(RecoveryContextRequest):
    case_id: str
    verification_finding: VerificationFinding
    payment_finding: PaymentFinding | None = None
    contract_finding: ContractFinding | None = None


class RecoveryDraft(BaseModel):
    channel: str
    subject: str
    body: str
    requires_human_approval: bool = True
    execution_status: str = "not_executed"


class RecoveryRecommendation(BaseModel):
    case_id: str
    primary_action: RecoveryAction
    rationale: str
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    considered_factors: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    alternatives: list[RecoveryAction] = Field(default_factory=list)
    draft: RecoveryDraft | None = None
    requires_human_approval: bool = True
    consequential_action_executed: bool = False
    reasoning_provider: str = "deterministic_safety_policy"
    warnings: list[str] = Field(default_factory=list)
    agent_version: str = "recovery-strategist-v1"
