from datetime import date
from decimal import Decimal
from models.domain import CaseState,Invoice,Payment,CreditNote,ContractTerms
from workflows.supervisor import investigate
def test_contradiction_is_verified():
    state=CaseState(case_id='case-4',customer='Demo',invoice=Invoice(number='INV-4',amount=Decimal('500000'),issue_date=date(2025,1,1),due_date=date(2025,2,1)),payments=[Payment(reference='PAY-4',amount=Decimal('300000'),paid_date=date(2025,2,2))],credit_notes=[CreditNote(reference='CN-4',amount=Decimal('50000'))],contract=ContractTerms(payment_days=30),documents=[{'id':'email-1','name':'buyer-email.txt','metadata':{'claimed_outstanding':'200000'}}])
    result=investigate(state)
    assert result.agent_findings['payment']['outstanding']=='150000'
    assert result.verification.status=='resolved'
    assert result.final_recommendation.requires_human_approval
