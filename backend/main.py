from __future__ import annotations
import uuid
from pathlib import Path
from fastapi import FastAPI,HTTPException,UploadFile,File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from models.domain import CaseState,Invoice,Payment,CreditNote,ContractTerms
from services.store import CASES
from workflows.supervisor import investigate
app=FastAPI(title='Vasool Raja API'); app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173'],allow_methods=['*'],allow_headers=['*'])
class CaseCreate(BaseModel): customer:str; invoice:Invoice|None=None; payments:list[Payment]=[]; credit_notes:list[CreditNote]=[]; contract:ContractTerms|None=None; disputes:list[str]=[]
class Approval(BaseModel): decision:str
@app.get('/health')
def health(): return {'status':'ok'}
@app.post('/api/v1/cases',response_model=CaseState)
def create_case(data:CaseCreate):
    state=CaseState(case_id=str(uuid.uuid4()),customer=data.customer,invoice=data.invoice,payments=data.payments,credit_notes=data.credit_notes,contract=data.contract,disputes=data.disputes); CASES[state.case_id]=state; return state
@app.get('/api/v1/cases',response_model=list[CaseState])
def cases(): return list(CASES.values())
def get_case(case_id):
    if case_id not in CASES: raise HTTPException(404,'Case not found')
    return CASES[case_id]
@app.get('/api/v1/cases/{case_id}',response_model=CaseState)
def case(case_id:str): return get_case(case_id)
@app.post('/api/v1/cases/{case_id}/documents',response_model=CaseState)
async def upload(case_id:str,file:UploadFile=File(...),claimed_outstanding:str|None=None):
    state=get_case(case_id); content=await file.read()
    if len(content)>10_000_000: raise HTTPException(413,'File too large')
    if Path(file.filename or '').suffix.lower() not in {'.pdf','.png','.jpg','.jpeg','.txt','.eml'}: raise HTTPException(415,'Unsupported file type')
    metadata={'claimed_outstanding':claimed_outstanding} if claimed_outstanding else {}
    state.documents.append({'id':str(uuid.uuid4()),'name':file.filename,'size':len(content),'metadata':metadata}); return state
@app.get('/api/v1/cases/{case_id}/documents')
def documents(case_id:str): return get_case(case_id).documents
@app.post('/api/v1/cases/{case_id}/investigate',response_model=CaseState)
def run(case_id:str): return investigate(get_case(case_id))
@app.get('/api/v1/cases/{case_id}/timeline')
def timeline(case_id:str): return get_case(case_id).timeline
@app.get('/api/v1/cases/{case_id}/evidence')
def evidence(case_id:str): return get_case(case_id).evidence
@app.get('/api/v1/cases/{case_id}/recommendation')
def recommendation(case_id:str): return get_case(case_id).final_recommendation
@app.post('/api/v1/cases/{case_id}/approve',response_model=CaseState)
def approve(case_id:str,data:Approval):
    state=get_case(case_id); state.human_approval=data.decision; return state
