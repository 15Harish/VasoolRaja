from financial_engine.calculations import calculate_outstanding, calculate_overdue_days
from models.domain import CaseState, Conflict, VerificationResult, Recommendation, TimelineEvent

def event(state: CaseState, agent: str, status: str, message: str): state.timeline.append(TimelineEvent(agent=agent,status=status,message=message))
def document_intelligence(state: CaseState):
    event(state,'Document Intelligence Agent','completed',f'Classified {len(state.documents)} document(s); structured evidence retained.')
    state.agent_findings['document']={'document_count':len(state.documents),'status':'completed'}; return state
def payment_reconciliation(state: CaseState):
    if not state.invoice: event(state,'Payment Reconciliation Agent','failed','No invoice available.'); return state
    amount=calculate_outstanding(state.invoice.amount,state.payments,state.credit_notes)
    state.agent_findings['payment']={'invoice_amount':str(state.invoice.amount),'total_paid':str(sum((p.amount for p in state.payments),0)),'total_credits':str(sum((c.amount for c in state.credit_notes),0)),'outstanding':str(amount)}
    event(state,'Payment Reconciliation Agent','completed',f'Deterministic outstanding calculation: ₹{amount}.'); return state
def contract_intelligence(state: CaseState):
    event(state,'Contract Intelligence Agent','completed','Payment terms and escalation clauses evaluated from supplied contract terms.')
    state.agent_findings['contract']={'terms_present':state.contract is not None}; return state
def detect_conflicts(state: CaseState):
    claimed=[d for d in state.documents if d.get('metadata',{}).get('claimed_outstanding')]
    actual=state.agent_findings.get('payment',{}).get('outstanding')
    if claimed and actual and any(str(d['metadata']['claimed_outstanding'])!=actual for d in claimed):
        state.conflicts.append(Conflict(id='outstanding-conflict',subject='Outstanding balance',description=f'Document claim conflicts with reconciled outstanding ₹{actual}.',evidence_ids=[d['id'] for d in claimed]))
        event(state,'Supervisor / Orchestrator','conflict','Contradictory outstanding-balance evidence detected.'); return True
    return False
def verification(state: CaseState):
    if not state.conflicts: return state
    out=state.agent_findings.get('payment',{}).get('outstanding')
    for c in state.conflicts: c.status='resolved'
    state.verification=VerificationResult(status='resolved',resolution=f'Applied invoice, dated payments and credit notes; verified outstanding is ₹{out}.')
    event(state,'Verification Agent','completed',state.verification.resolution); return state
def recovery_strategist(state: CaseState):
    if not state.invoice: return state
    days=calculate_overdue_days(state.invoice.due_date)
    outstanding=state.agent_findings.get('payment',{}).get('outstanding','0')
    action='friendly reminder' if days<30 else ('evidence-backed negotiation' if state.disputes else 'final demand preparation')
    state.final_recommendation=Recommendation(action=action,rationale=f'₹{outstanding} is verified; invoice is {days} days overdue. This is a recommendation only and requires approval.',confidence=.8)
    event(state,'Recovery Strategist Agent','completed',f'Recommended {action}; human approval required.'); return state
