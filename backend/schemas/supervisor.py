"""Public workflow, event, chat, and approval contracts for the Supervisor."""
from __future__ import annotations

from datetime import datetime, timezone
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
    lifecycle: CaseLifecycle
    objective: str
    route: list[str]
    tools_used: list[str]
    events: list[SupervisorEvent]
    verification: VerificationFinding | None = None
    recommendation: RecoveryRecommendation | None = None
    approval_required: bool = True
    supervisor_message: str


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
