# API

Interactive OpenAPI documentation is served at `/docs`.

## Available in the Document Intelligence stage

- `POST /api/v1/cases` — create an in-memory case.
- `GET /api/v1/cases`, `GET /api/v1/cases/{case_id}` — list or retrieve cases.
- `POST /api/v1/cases/{case_id}/documents` — preserve an original upload and return `DocumentUploadResponse`, including a structured `DocumentFinding`.
- `GET /api/v1/cases/{case_id}/documents` — list safe document metadata.
- `GET /api/v1/cases/{case_id}/documents/{document_id}/finding` — retrieve the evidence-backed extraction; it enforces case ownership.
- `POST /api/v1/demo/seed` — seed safe raw-document manifests only. It excludes answer-key files and label fields.

## Payment Reconciliation stage

- `POST /api/v1/cases/{case_id}/payments/reconcile` runs deterministic payment reconciliation from a typed `PaymentReconciliationInput`; URL, body, and any stored case invoice must agree.
- `GET /api/v1/cases/{case_id}/payments/finding` retrieves the stored `PaymentFinding` for that case, with case isolation.

## Contract Intelligence stage

- `POST /api/v1/cases/{case_id}/contracts/analyze` analyzes one or more case-owned, uploaded contract document IDs from preserved originals.
- `GET /api/v1/cases/{case_id}/contracts/finding` retrieves the stored clause-level `ContractFinding` for that case.

## Evidence Agent Update 1.1

- `POST /api/v1/cases/{case_id}/evidence/analyze` links and scores support, contradiction, ambiguity, and missing evidence from stored Document, Payment, and optional Contract findings.
- `GET /api/v1/cases/{case_id}/evidence/finding` retrieves the case-isolated `EvidenceFinding`.
- `GET /api/v1/cases/{case_id}/agents/{agent_name}/result` returns the normalized common output envelope for any of the seven agent names.

Evidence analysis returns `409` until Document and Payment findings exist. A missing Contract finding is represented as missing evidence rather than invented. The Supervisor now executes this stage before Verification.

## Dashboard and agent analytics

- `GET /api/v1/dashboard/summary` returns compact portfolio financial and attention totals.
- `GET /api/v1/dashboard/attention` returns exception-focused cases; healthy cases stay in All Cases.
- `GET /api/v1/dashboard/aging` returns computed overdue buckets and verified amounts.
- `GET /api/v1/dashboard/issues` returns issue-category counts.
- `GET /api/v1/dashboard/evidence-health` and `/payment-health` return chart-ready specialist aggregates.
- `GET /api/v1/agents/{agent_name}/stats` returns the selected specialist analytics dataset.

Chart datasets are computed from backend findings; the frontend does not hard-code case statistics.

## Verification stage

- `POST /api/v1/cases/{case_id}/verify` independently checks stored Payment and Contract findings against preserved raw documents and calculates the verified financial state.
- `GET /api/v1/cases/{case_id}/verification` retrieves the case-isolated `VerificationFinding`.

Verification returns `409` until Payment and Contract findings and preserved raw originals exist.

## Recovery Strategy stage

- `POST /api/v1/cases/{case_id}/strategy` accepts recovery context and prepares an evidence-backed `RecoveryRecommendation` from stored verified state.
- `GET /api/v1/cases/{case_id}/strategy` retrieves the stored, case-isolated recommendation.

Strategy returns `409` until Verification exists. The API intentionally has no autonomous send, demand, escalation, or execution endpoint.

## Supervisor / Orchestrator stage

- `POST /api/v1/cases/{case_id}/investigate` runs the conditional LangGraph investigation from case-owned original documents. Optional context includes objective, days overdue, relationship risk, dispute status, and `force_refresh`.
- `GET /api/v1/cases/{case_id}/supervisor` returns the latest route, tools, lifecycle, events, Verification result, and recommendation.
- `GET /api/v1/cases/{case_id}/events` returns persisted Supervisor events for polling.
- `POST /api/v1/cases/{case_id}/supervisor/chat` answers grounded case or portfolio questions through controlled tools and persists both messages.
- `GET /api/v1/cases/{case_id}/supervisor/conversation` returns that case's isolated chat history.
- `POST /api/v1/cases/{case_id}/supervisor/approval` records `approved`, `rejected`, or `request_revision` and appends an event.

Investigation returns `409` if the case has no safe, case-owned raw documents. Approval never executes the recommendation. The legacy timeline, evidence, recommendation, and approval compatibility endpoints remain available, but new clients should use the Supervisor endpoints above.
