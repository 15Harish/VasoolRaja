# Vasool Raja

Local MVP for evidence-driven MSME delayed-payment investigation and recovery planning. The application has exactly six workflow roles: Supervisor / Orchestrator, Document Intelligence, Payment Reconciliation, Contract Intelligence, Verification, and Recovery Strategist.

## Run

`cd backend; python -m pip install -r requirements.txt; uvicorn main:app --reload`

In a second terminal: `cd frontend; npm install; npm run dev`.

Run `pytest tests/unit` from `backend` with `PYTHONPATH=.`. The UI is at `http://localhost:5173`; API docs are at `http://localhost:8000/docs`.

## Safety

Documents are untrusted data. This MVP never sends notices, transfers funds, or initiates legal action; recommendations require an explicit human approval API call.
