from langgraph.graph import StateGraph, END
from agents.agents import document_intelligence,payment_reconciliation,contract_intelligence,detect_conflicts,verification,recovery_strategist,event
from models.domain import CaseState

def wrap(fn):
    def node(data: dict): fn(data['state']); return data
    return node
def route_after_payment(data: dict):
    return 'contract' if data['state'].contract else 'conflict_check'
def route_after_contract(data: dict): return 'conflict_check'
def conflict_check(data: dict):
    data['conflict'] = detect_conflicts(data['state']); return data
def route_conflict(data: dict): return 'verification' if data.get('conflict') else 'recovery'
def finish(data: dict):
    event(data['state'],'Supervisor / Orchestrator','completed','Conditional LangGraph investigation complete; approval pending.'); return data

builder=StateGraph(dict)
builder.add_node('document',wrap(document_intelligence)); builder.add_node('payment',wrap(payment_reconciliation)); builder.add_node('contract',wrap(contract_intelligence)); builder.add_node('conflict_check',conflict_check); builder.add_node('verification',wrap(verification)); builder.add_node('recovery',wrap(recovery_strategist)); builder.add_node('finish',finish)
builder.set_entry_point('document'); builder.add_edge('document','payment'); builder.add_conditional_edges('payment',route_after_payment,{'contract':'contract','conflict_check':'conflict_check'}); builder.add_edge('contract','conflict_check'); builder.add_conditional_edges('conflict_check',route_conflict,{'verification':'verification','recovery':'recovery'}); builder.add_edge('verification','recovery'); builder.add_edge('recovery','finish'); builder.add_edge('finish',END)
supervisor_graph=builder.compile()
def investigate(state: CaseState) -> CaseState:
    event(state,'Supervisor / Orchestrator','started','Assessing evidence and conditionally routing six specialist roles.')
    return supervisor_graph.invoke({'state':state})['state']
