# Vasool Raja Update 1.1 agent and architecture audit

Date: 29 August 2026

## Current architecture

- FastAPI exposes case, document, payment, contract, evidence, verification, strategy, and Supervisor APIs.
- React/Vite provides the existing single-page command center. No Update 1.1 UI redesign has been performed.
- Document, Payment, Contract, Evidence, Verification, Recovery Strategy, and Supervisor form the approved seven-agent workflow.
- Following explicit approval, Evidence is a LangGraph node and its relationship map is independently audited by Verification.
- In-memory stores remain authoritative for findings and conversations; local originals are retained beneath the ignored upload directory.

## Output standardization

`StructuredAgentResult` provides a common, non-breaking envelope for all seven agents: agent name, case, status, summary, structured findings, statistics, evidence IDs, warnings, errors, confidence, review requirement, provider, and output version. Existing domain-specific response models remain authoritative.

The normalized view is available from:

```text
GET /api/v1/cases/{case_id}/agents/{agent_name}/result
```

## Gemini audit

| Component | Current behavior |
| --- | --- |
| Document Intelligence | Structured Gemini extraction with verbatim citation validation; deterministic fallback |
| Payment Reconciliation | Deterministic evidence rules and Decimal arithmetic |
| Contract Intelligence | Deterministic clause extraction |
| Evidence | Deterministic links, scores, and statuses; Gemini may only rewrite reasoning for an existing claim and may lower confidence |
| Verification | Deterministic independent evidence and arithmetic checks |
| Recovery Strategy | Deterministic safety policy |
| Supervisor | Optional grounded Gemini response with deterministic fallback |

Gemini calls use a ten-second client timeout and a shared failure cooldown. A live provider check reached Gemini but returned HTTP 429 because the configured project had no available quota. The application retained deterministic results and did not fabricate an AI response.

## Reliability and security findings

- The Chrome freeze root cause and fix are recorded in `docs/update-1.1-freeze-report.md`.
- Dataset answer keys remain outside production agent inputs; evaluators open ground truth only after outputs exist.
- The tracked-file secret scan is clean. Secrets remain server-side and `.env` is ignored.
- Consequential recovery actions still require human approval and are never executed by the application.
