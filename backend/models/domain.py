from __future__ import annotations
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field

class DocumentType(str, Enum):
    invoice='invoice'; contract='contract'; payment_record='payment_record'; credit_note='credit_note'; delivery_proof='delivery_proof'; email='email'; other='other'
class Evidence(BaseModel):
    document_id: str; document_name: str; value: str; page: int|None=None; location: str|None=None; confidence: float=1.0
class Invoice(BaseModel):
    number: str; amount: Decimal; issue_date: date; due_date: date
class Payment(BaseModel):
    reference: str; amount: Decimal; paid_date: date; invoice_number: str|None=None
class CreditNote(BaseModel):
    reference: str; amount: Decimal; invoice_number: str|None=None
class ContractTerms(BaseModel):
    payment_days: int|None=None; interest_rate: Decimal|None=None; dispute_window_days: int|None=None; escalation_clause: str|None=None
class Conflict(BaseModel):
    id: str; subject: str; description: str; evidence_ids: list[str]; status: Literal['open','resolved','unresolved']='open'
class VerificationResult(BaseModel):
    status: Literal['not_required','resolved','unresolved']='not_required'; resolution: str|None=None; evidence: list[Evidence]=Field(default_factory=list)
class Recommendation(BaseModel):
    action: str; rationale: str; confidence: float; requires_human_approval: bool=True
class TimelineEvent(BaseModel):
    agent: str; status: str; message: str; at: datetime=Field(default_factory=lambda: datetime.now(timezone.utc))
class CaseState(BaseModel):
    case_id: str; customer: str; customer_email: str|None=None; customer_phone: str|None=None; invoice: Invoice|None=None; contract: ContractTerms|None=None; payments: list[Payment]=Field(default_factory=list); credit_notes: list[CreditNote]=Field(default_factory=list)
    documents: list[dict]=Field(default_factory=list); evidence: list[Evidence]=Field(default_factory=list); disputes: list[str]=Field(default_factory=list); agent_findings: dict[str, dict]=Field(default_factory=dict)
    conflicts: list[Conflict]=Field(default_factory=list); verification: VerificationResult=Field(default_factory=VerificationResult); recovery_options: list[str]=Field(default_factory=list); final_recommendation: Recommendation|None=None; human_approval: str|None=None; timeline: list[TimelineEvent]=Field(default_factory=list)
