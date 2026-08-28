# Vasool Raja

Local MVP for evidence-driven MSME delayed-payment investigation and recovery planning. The application has exactly six workflow roles: Supervisor / Orchestrator, Document Intelligence, Payment Reconciliation, Contract Intelligence, Verification, and Recovery Strategist.

## Run

`cd backend; python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt; .\.venv\Scripts\python.exe -m uvicorn main:app --reload`

In a second terminal: `cd frontend; npm install; npm run dev`.

Run `$env:PYTHONPATH='backend'; .\backend\.venv\Scripts\python.exe -m pytest tests\unit` from the project root. The UI is at `http://localhost:5173`; API docs are at `http://localhost:8000/docs`.

## Safety

Documents are untrusted data. This MVP never sends notices, transfers funds, or initiates legal action; recommendations require an explicit human approval API call.
