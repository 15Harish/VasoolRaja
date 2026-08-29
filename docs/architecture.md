# Architecture

## Current staged scope

Agents 1–4 are approved; Agent 5 is implemented and at its completion gate:

```text
Original upload
  -> validation + local original-file storage
  -> document parser (PyMuPDF first, pypdf fallback for selectable text)
  -> OCR attempt for image-only files
  -> Gemini structured extraction when configured
  -> deterministic extraction and citation validation
  -> Pydantic DocumentFinding response

Raw payment/credit records
  -> strict Pydantic input contracts
  -> deterministic status + exact invoice/UTR matching
  -> duplicate and ambiguity quarantine
  -> approved-credit filter
  -> Decimal financial engine
  -> evidence-backed PaymentFinding response

Preserved contract originals
  -> validated PDF/text/JSON parsing
  -> clause-section segmentation
  -> supported/ambiguous/not-found rule classification
  -> exact source citation validation
  -> non-advisory ContractFinding response

DocumentFinding + PaymentFinding + ContractFinding + preserved originals
  -> raw citation validation
  -> independent payment arithmetic
  -> invoice/PO + delivery/contract conflict checks
  -> explicit resolution or escalation
  -> deterministic verified financial state
  -> VerificationFinding response

VerificationFinding + recovery context
  -> unresolved-state safety gate
  -> zero-balance and relationship-risk safeguards
  -> least-destructive controlled action selection
  -> optional unsent approval-required draft
  -> RecoveryRecommendation response

CaseState + objective
  -> conditional LangGraph planner
  -> real Document, Payment, and Contract tools
  -> conflict assessment and independent Verification
  -> safe Recovery Strategy selection
  -> persisted lifecycle events and grounded chat tools
  -> human approval, rejection, or revision record only
```

The FastAPI API retains cases in memory during this phase. `backend/services/document_store.py` is the storage boundary; it stores originals behind generated keys and never returns local filesystem paths. Supabase integration is intentionally not represented as complete until its repository and Storage implementation are added and tested.

## Extraction providers

Gemini is used only when the required `GEMINI_API_KEY` and `GEMINI_MODEL` environment values are both present. It is asked for structured output at temperature zero. Every Gemini field is discarded unless its quoted source and value can be verified in the extracted page text. Deterministic extraction remains available without credentials and extracts only directly labelled facts.

PyMuPDF is attempted first as the required PDF parser. On this Windows environment its native DLL could not load, so the parser falls back to `pypdf` for selectable-text PDFs and `pypdfium2` to render image-only PDFs. Tesseract is installed for PNG/JPEG and image-only-PDF OCR. OCR failures remain explicit and never fabricate text.

## Approval boundary

All five specialist stages and the approved Supervisor implementation are available through explicit endpoints. The final cross-agent protocol passes. The Supervisor can coordinate analysis and prepare a recommendation, but its tool registry deliberately contains no consequential execution capability.
