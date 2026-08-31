# VasoolRaja

VasoolRaja is an agentic receivables recovery intelligence system for understanding why an invoice remains unpaid. It combines invoice, payment, contract, delivery, purchase-order, and communication evidence before deciding what should happen next. It supports a finance operator's investigation; it does not automatically contact customers or execute recovery actions.

## Problem

An outstanding balance alone does not explain whether the invoice was correct, a payment was already made but unmatched, delivery was late, a deduction is contractual, a dispute exists, or evidence is missing. VasoolRaja focuses on the practical question: **Why is this money still stuck?**

## What it does

Each case is a folder of available business records:

- invoice and invoice metadata
- payment records and UTRs
- contract and commercial terms
- purchase order
- delivery proof or goods receipt
- customer and seller communications
- credit notes and other case-owned documents

The application extracts structured facts with citations, reconciles payments using deterministic Decimal arithmetic, reads contract rules, links supporting and contradicting claims, independently verifies the financial state, and prepares a conservative recovery recommendation. Missing or conflicting information remains explicit.

## Architecture

    CASE
      |
      v
    AI SUPERVISOR
    inspect state and choose the next step
      |
      +--> Document Intelligence
      +--> Payment Reconciliation
      +--> Contract Intelligence
      +--> Evidence
              |
              v
        Supervisor reassessment
              |
              v
        Verification
              |
              v
        Recovery Strategy
              |
        +-----+-----+
        |           |
        v           v
    Human review  Resolve / prepare
        |
        v
    Approval gate

Delivery evidence is supported and interpreted by Document Intelligence and Verification. There is no separate delivery-agent module in this repository. The Supervisor uses a conditional LangGraph workflow, reassesses specialist findings, and only proceeds to strategy when verification permits it.

## Agents

| Component | Responsibility |
| --- | --- |
| Document Intelligence | Classify supported files and extract fields with source/page/row citations. |
| Payment Reconciliation | Match completed, failed, duplicate-looking, ambiguous, and unapplied payments. |
| Contract Intelligence | Extract clause-level payment, deduction, penalty, dispute, and escalation rules. |
| Evidence | Cross-reference claims and identify supporting, contradicting, and missing evidence. |
| Verification | Validate citations, arithmetic, invoice/PO relationships, delivery deductions, credits, and finality. |
| Recovery Strategy | Recommend the least-destructive next step and prepare an approval-gated draft. |
| AI Supervisor | Coordinate the workflow, record events, answer grounded questions, and enforce human approval. |

Gemini is optional. With GEMINI_API_KEY and GEMINI_MODEL configured, it can provide structured document extraction and controlled narrative responses. Deterministic, evidence-validated fallbacks remain available. Financial calculations and safety gates remain in code.

## Repository layout

    backend/                 FastAPI API, agents, schemas and processing services
    frontend/                React + Vite dashboard and landing page
    demo_data/source/        Supplied case documents and RecoverOS dataset
    tests/                   Unit, integration and adversarial tests
    artifacts/evaluations/   Benchmark outputs
    docs/                    Architecture, API, dataset, security and evaluation notes

The production-facing demo loader reads case-owned source files and deliberately does not read ground_truth.json. Ground truth is reserved for evaluation modules.

## Run locally

### Backend

    cd backend
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

API: http://localhost:8000  
OpenAPI docs: http://localhost:8000/docs

### Frontend

In a second terminal:

    cd frontend
    npm install
    npm run dev -- --host 0.0.0.0

Product landing page: http://localhost:5173
Investigation dashboard: http://localhost:5173/dashboard
Product overview alias: http://localhost:5173/about

## API surface

Routes are grouped under /api/v1:

| Route group | Purpose |
| --- | --- |
| /demo/seed, /demo/analyze | Load and analyze supplied case folders. |
| /dashboard/* | Summary, attention, aging, issue, evidence-health, and payment-health analytics. |
| /cases | Create, list, inspect, upload documents, and access findings. |
| /cases/{case_id}/investigate | Run the Supervisor workflow. |
| /cases/{case_id}/supervisor/* | Results, events, chat, conversations, and approvals. |
| /cases/{case_id}/payments/* | Payment reconciliation findings. |
| /cases/{case_id}/contracts/* | Contract findings. |
| /cases/{case_id}/evidence/* | Evidence relationships. |
| /cases/{case_id}/verify and /strategy | Independent verification and recovery strategy. |

## Safety and data handling

- Uploads are validated for size, extension, and basic signatures.
- Prompt-injection-like instructions in documents are treated as untrusted content.
- Evidence citations remain linked to source documents, pages, sections, or CSV rows.
- Unsupported deductions and unresolved conflicts do not reduce the verified balance.
- Approval records a human decision; no email, WhatsApp, SMS, payment, or recovery API is called automatically.
- Uploads are stored locally under backend/var/uploads/.
- Findings, events, conversations, recommendations, and decisions currently use in-memory storage.
- Authentication and managed persistence are not implemented; cases and findings remain local/in-memory.

## Configuration

Copy .env.example to .env:

    GEMINI_API_KEY=        optional Gemini API key
    GEMINI_MODEL=          optional model name
    TESSERACT_CMD=         Tesseract path required for scanned/image-only uploads
    MAX_UPLOAD_BYTES=      upload limit (default: 10000000)
    LOCAL_UPLOAD_ROOT=     local upload directory

Without Gemini credentials, deterministic local extraction remains available. Scanned image-only documents require Tesseract; unavailable OCR is reported rather than replaced with fabricated text. Recreate `.venv` after moving or cloning the repository because virtual environments store machine-specific interpreter paths.

## Tests and evaluations

    .\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
    .\backend\.venv\Scripts\python.exe -m pytest tests -q

Evaluator modules can be run from backend:

    Push-Location backend
    .\.venv\Scripts\python.exe -m evaluation.document_evaluator
    .\.venv\Scripts\python.exe -m evaluation.payment_evaluator
    .\.venv\Scripts\python.exe -m evaluation.contract_evaluator
    .\.venv\Scripts\python.exe -m evaluation.evidence_evaluator
    .\.venv\Scripts\python.exe -m evaluation.verification_evaluator
    .\.venv\Scripts\python.exe -m evaluation.recovery_strategy_evaluator
    .\.venv\Scripts\python.exe -m evaluation.supervisor_evaluator
    .\.venv\Scripts\python.exe -m evaluation.protocol_evaluator
    Pop-Location

Benchmark outputs are written under artifacts/evaluations/. See docs/architecture.md, docs/api.md, docs/dataset.md, docs/security.md, and docs/evaluation.md.

## Current limitations

This is a local hackathon implementation. Persistence, authentication, deployment infrastructure, and external recovery execution are outside the current scope. The system prepares evidence-backed recommendations and drafts for human review; it does not send messages or collect payment on a user's behalf.

## Deploy to Vercel

The root `vercel.json` deploys the Vite frontend and FastAPI backend as one Vercel Services project. Use repository root `./` and the `Services` preset. See `docs/vercel.md` for exact environment variables, verification steps, and serverless persistence/OCR limitations.
