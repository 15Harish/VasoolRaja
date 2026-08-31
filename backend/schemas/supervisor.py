"""Public workflow, event, chat, and approval contracts for the Supervisor."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from schemas.recovery_strategy import RecoveryContextRequest, RecoveryRecommendation
from schemas.verification import VerificationFinding


class CaseLifecycle(str, Enum):
    NEW = "new"
    INGESTING = "ingesting"
    EXTRACTING = "extracting"
    INVESTIGATING = "investigating"
    VERIFYING = "verifying"
    ACTION_REQUIRED = "action_required"
    HUMAN_REVIEW = "human_review"
    APPROVED = "approved"
    ACTION_PREPARED = "action_prepared"
    RESOLVED = "resolved"
    EXTRACTION_FAILED = "extraction_failed"
    CONFLICT_DETECTED = "conflict_detected"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    VERIFICATION_UNRESOLVED = "verification_unresolved"
    WAITING_FOR_INFORMATION = "waiting_for_information"


class SupervisorDecisionAction(str, Enum):
    RUN_AGENT = "RUN_AGENT"
    RETRY_AGENT = "RETRY_AGENT"
    SKIP_AGENT = "SKIP_AGENT"
    REQUEST_MISSING_DOCUMENT = "REQUEST_MISSING_DOCUMENT"
    REQUEST_PAYMENT_CONFIRMATION = "REQUEST_PAYMENT_CONFIRMATION"
    RECONCILE_CONFLICT = "RECONCILE_CONFLICT"
    VERIFY = "VERIFY"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    PROCEED_TO_STRATEGY = "PROCEED_TO_STRATEGY"
    REQUEST_APPROVAL = "REQUEST_APPROVAL"
    RESOLVE_CASE = "RESOLVE_CASE"


class MoneyStuckReason(str, Enum):
    PAYMENT_NOT_MADE = "PAYMENT_NOT_MADE"
    PAYMENT_UNAPPLIED = "PAYMENT_UNAPPLIED"
    PAYMENT_REFERENCE_MISSING = "PAYMENT_REFERENCE_MISSING"
    PARTIAL_PAYMENT = "PARTIAL_PAYMENT"
    DUPLICATE_PAYMENT = "DUPLICATE_PAYMENT"
    FAILED_PAYMENT = "FAILED_PAYMENT"
    UNSUPPORTED_DEDUCTION = "UNSUPPORTED_DEDUCTION"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    MISSING_DOCUMENT = "MISSING_DOCUMENT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    FULLY_PAID = "FULLY_PAID"
    PAYMENT_NOT_MATCHED = "PAYMENT_NOT_MATCHED"
    CONTRACT_CONFLICT = "CONTRACT_CONFLICT"
    DELIVERY_DISPUTE = "DELIVERY_DISPUTE"
    QUALITY_DISPUTE = "QUALITY_DISPUTE"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    NO_OUTSTANDING_BALANCE = "NO_OUTSTANDING_BALANCE"
    INVOICE_ERROR = "INVOICE_ERROR"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class SupervisorDecision(BaseModel):
    next_action: SupervisorDecisionAction
    target_agent: str | None = None
    reason: str = ""
    required_evidence: list[str] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0, le=1)
    planner_provider: str = "deterministic_safety_policy"


class SupervisorPlanProposal(BaseModel):
    """A planner proposal. It has no authority until deterministic validation."""

    next_action: SupervisorDecisionAction
    target_agent: str | None = None
    reason: str = Field(min_length=1, max_length=1200)
    required_evidence: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)


class SupervisorFinancialSummary(BaseModel):
    invoice_amount: Decimal | None = None
    verified_paid: Decimal | None = None
    approved_credits: Decimal | None = None
    verified_deductions: Decimal | None = None
    verified_outstanding: Decimal | None = None
    is_final: bool = False


class SupervisorAgentSummary(BaseModel):
    status: str
    finding_count: int = 0
    requires_review: bool = False


class MoneyStuck(BaseModel):
    status: Literal["STUCK", "RESOLVED", "UNKNOWN"] = "UNKNOWN"
    primary_reason: MoneyStuckReason
    explanation: str
    amount_at_risk: Decimal | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    what_can_resolve_it: str | None = None
    next_action: SupervisorDecisionAction | None = None
    confidence: float = Field(default=1.0, ge=0, le=1)


class SupervisorEventType(str, Enum):
    INVESTIGATION_STARTED = "investigation_started"
    DOCUMENT_AGENT_STARTED = "document_agent_started"
    DOCUMENT_AGENT_COMPLETED = "document_agent_completed"
    PAYMENT_AGENT_STARTED = "payment_agent_started"
    PAYMENT_AGENT_COMPLETED = "payment_agent_completed"
    CONTRACT_AGENT_STARTED = "contract_agent_started"
    CONTRACT_AGENT_COMPLETED = "contract_agent_completed"
    EVIDENCE_AGENT_STARTED = "evidence_agent_started"
    EVIDENCE_AGENT_COMPLETED = "evidence_agent_completed"
    CONFLICT_DETECTED = "conflict_detected"
    VERIFICATION_STARTED = "verification_started"
    VERIFICATION_COMPLETED = "verification_completed"
    VERIFICATION_UNRESOLVED = "verification_unresolved"
    STRATEGY_STARTED = "strategy_started"
    STRATEGY_COMPLETED = "strategy_completed"
    MISSING_EVIDENCE = "missing_evidence"
    APPROVAL_REQUIRED = "approval_required"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVISION_REQUESTED = "revision_requested"
    PLAN_CREATED = "plan_created"
    ACTION_BLOCKED = "action_blocked"
    RETRY_SCHEDULED = "retry_scheduled"
    INFORMATION_REQUESTED = "information_requested"
    HUMAN_REVIEW_REQUIRED = "human_review_required"
    CASE_RESOLVED = "case_resolved"
    REPLAN_REQUESTED = "replan_requested"


class SupervisorEvent(BaseModel):
    event_id: str
    case_id: str
    event_type: SupervisorEventType
    agent: str
    lifecycle: CaseLifecycle
    message: str
    evidence_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SupervisorRunRequest(RecoveryContextRequest):
    objective: str = "Investigate the receivable and recommend the safest next action."
    force_refresh: bool = False


class SupervisorRunResult(BaseModel):
    case_id: str
    customer_name: str = "Unknown Customer"
    customer_email: str | None = None
    customer_phone: str | None = None
    lifecycle: CaseLifecycle
    objective: str
    route: list[str]
    tools_used: list[str]
    events: list[SupervisorEvent]
    verification: VerificationFinding | None = None
    recommendation: RecoveryRecommendation | None = None
    approval_required: bool = True
    supervisor_message: str
    decision: SupervisorDecision | None = None
    case_status: CaseLifecycle | None = None
    reason: str = ""
    what_we_know: list[str] = Field(default_factory=list)
    what_is_missing: list[str] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)
    financial_state: SupervisorFinancialSummary | None = None
    agent_findings: dict[str, SupervisorAgentSummary] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)
    next_step_for_human: str | None = None
    plan_history: list[SupervisorPlanProposal] = Field(default_factory=list)
    retry_counts: dict[str, int] = Field(default_factory=dict)
    money_stuck: MoneyStuck | None = None
    human_review_required: bool = False
    consequential_action_executed: bool = False


class SupervisorChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class SupervisorChatMessage(BaseModel):
    message_id: str
    case_id: str
    role: Literal["user", "assistant"]
    content: str
    tools_used: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    structured_response: "SupervisorStructuredResponse | None" = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SupervisorChatResponse(BaseModel):
    case_id: str
    message: SupervisorChatMessage
    conversation: list[SupervisorChatMessage]


class SupervisorStructuredResponse(BaseModel):
    answer: str
    summary: str
    # answer_type drives the frontend renderer selection
    answer_type: str = "TEXT"  # TEXT | INVESTIGATION_SUMMARY | FINANCIAL_SUMMARY | EVIDENCE_SUMMARY | CONFLICT_SUMMARY | RECOMMENDATION
    # agent_checks: internal agent names that completed, translated to chips by frontend
    agent_checks: list[str] = Field(default_factory=list)
    key_findings: list[str] = Field(default_factory=list)
    financial_breakdown: dict[str, str] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommended_action: str | None = None
    next_steps: list[str] = Field(default_factory=list)
    source_agents: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)


class SupervisorApprovalRequest(BaseModel):
    decision: Literal["approved", "rejected", "request_revision"]
    note: str | None = Field(default=None, max_length=2000)
