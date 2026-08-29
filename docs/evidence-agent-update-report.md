# Evidence Agent Update 1.1 report

Date: 29 August 2026  
Status: **PASS - standalone approval stage**

## Implementation

The Evidence Agent receives case-matched Document, Payment, and optional Contract findings. It creates claim-level evidence links, labels each relationship as supporting or contradicting, assigns deterministic strength and confidence, detects conflicting or ambiguous support, identifies missing evidence, and performs cross-document checks. Verification remains responsible for deciding what is true.

Gemini is constrained to rewriting the reasoning text of an already-existing claim. It cannot create claim IDs, alter evidence links or scores, change statuses, or raise confidence. Unknown generated claim IDs are discarded. Missing or invalid citations cannot be promoted to supported.

## Files

- `backend/agents/evidence.py`
- `backend/schemas/evidence.py`
- `backend/evaluation/evidence_evaluator.py`
- `backend/services/structured_outputs.py`
- `backend/core/gemini_reasoner.py`
- `backend/core/gemini_resilience.py`
- `backend/main.py`
- `backend/services/store.py`
- `tests/agents/test_evidence_agent.py`
- `tests/adversarial/test_evidence_agent_adversarial.py`
- `tests/agents/test_evidence_evaluation.py`
- `artifacts/evaluations/evidence/benchmark.json`

## Dataset cases exercised

- REC-2001: supported healthy evidence
- REC-2002: invoice and purchase-order conflict
- REC-2003: unsupported late-delivery deduction
- REC-2004: supported late-delivery deduction
- REC-2005: unmatched or failed payment
- REC-2006: credit-note evidence
- REC-2007: cross-document conflict holdout
- REC-2008: ambiguous duplicate-looking payment
- REC-2009: missing-contract holdout
- REC-2010: contradicted credit

REC-2007 and REC-2009 are fixed holdouts. Agent output is completed before evaluator-only ground truth is opened.

## Test and benchmark results

- Evidence-specific tests: **12 passed**.
- Complete backend suite: **135 passed**, with one upstream TestClient deprecation warning.
- Frontend production build: **passed**.
- Chrome investigation and 20 rapid case changes: **zero console/runtime errors** and bounded requests.
- Evidence support accuracy: **196/196 linked (100%)**.
- Evidence-link validity: **225/225 valid (100%)**.
- Contradiction/ambiguity detection: **100%**.
- Missing-evidence detection: **100%**.
- Cross-document accuracy: **100%**.
- Unsupported supported-claim rate: **0%**.

## Limitations and approval boundary

- The Evidence Agent is not integrated into LangGraph, Supervisor, Verification, or recovery decisions.
- No new Evidence UI or workflow visualization has been added.
- Live Gemini reasoning could not be validated beyond request/fallback behavior because the provider returned HTTP 429 quota exceeded.
- Findings remain in memory and are lost when the backend restarts.
- These dataset metrics validate the supplied scenarios; they are not a guarantee for unseen production documents.

