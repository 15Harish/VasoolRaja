# Document Intelligence evaluation

`backend/evaluation/document_evaluator.py` enforces the evaluation sequence:

```text
raw case documents -> Document Intelligence Agent -> agent output -> private ground truth -> metrics
```

The evaluator excludes `ground_truth.json` from every document list, runs the agent, and only then reads its answer key. It measures whether the extracted invoice principal (base amount when present, otherwise total amount) matches the private `invoice_amount`, whether every evidence quote is verbatim in its original document, and whether any output claim lacks a valid citation.

## Latest benchmark

Artifact: [benchmark.json](../artifacts/evaluations/document/benchmark.json)

- Development: 8 cases, 54 documents.
- Holdout: 2 cases, 15 documents.
- Ground-truth principal agreement: **10/10 (100%)**.
- Evidence citation validity: **414/414 (100%)**.
- Unsupported-claim rate: **0/414 (0%)**.

This is an Agent 1 extraction benchmark only; it does not validate legal/commercial interpretation, verification, recoverable amounts, or recovery strategy. The known `data/case_015` answer-key inconsistency is outside this benchmark and remains quarantined.

# Payment Reconciliation evaluation

`backend/evaluation/payment_evaluator.py` uses the same output-before-ground-truth sequence. It evaluates the ten payment-focused REC-2000 cases, with REC-2007 and REC-2009 fixed as holdouts. It measures confirmed paid amounts (excluding merely inferred payments), explicitly approved credits, deterministic arithmetic, curated record decisions, and verbatim source citations.

Artifact: [payment benchmark](../artifacts/evaluations/payment/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Confirmed-paid amount accuracy: **10/10 (100%)**.
- Explicit approved-credit accuracy: **2/2 (100%)**.
- Financial arithmetic accuracy: **10/10 (100%)**.
- Curated payment/credit decision accuracy: **14/14 (100%)**.
- Evidence citation validity: **24/24 (100%)**.
- Unsupported-claim rate: **0/24 (0%)**.

The extracted invoice evidence reports document grand totals in this corpus, while private labels often report pre-tax principal. The benchmark therefore scores payment and credit amounts directly and separately verifies arithmetic against the invoice amount supplied to the agent; it does not conflate those two invoice semantics. Contractual deductions and recovery decisions remain outside Agent 2.

# Contract Intelligence evaluation

`backend/evaluation/contract_evaluator.py` runs the Contract Agent on raw contract files before opening private ground truth. It uses the same eight development cases and fixed REC-2007/REC-2009 holdouts, and measures clause retrieval, supported-rule interpretation, labeled scenario coverage, missing-contract handling, and verbatim citations.

Artifact: [contract benchmark](../artifacts/evaluations/contract/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Expected clause retrieval: **26/26 (100%)**.
- Supported-rule interpretation: **26/26 (100%)**.
- Labeled scenario checks: **10/10 (100%)**.
- Missing-contract handling: **1/1 (100%)**.
- Evidence citation validity: **28/28 (100%)**.
- Unsupported-claim rate: **0/28 (0%)**.

Separate adversarial tests cover ambiguous wording, conflicting terms across contracts, prompt injection inside a contract, malformed JSON, absent clauses, and non-advisory language. The evaluator does not score enforceability or legal correctness; those are deliberately outside the agent’s responsibility.

# Evidence Agent Update 1.1 evaluation

`backend/evaluation/evidence_evaluator.py` completes each standalone Evidence finding before opening evaluator-only ground truth. It uses eight development cases and the fixed REC-2007/REC-2009 holdouts. It measures support links, evidence-link validity, contradiction or ambiguity signals, missing-evidence detection, and cross-document outcomes.

Artifact: [Evidence benchmark](../artifacts/evaluations/evidence/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Evidence support accuracy: **196/196 (100%)**.
- Evidence-link validity: **225/225 (100%)**.
- Contradiction/ambiguity detection: **10/10 scenario signals (100%)**.
- Missing-evidence detection: **10/10 (100%)**.
- Cross-document accuracy: **10/10 (100%)**.
- Unsupported supported-claim rate: **0%**.

This benchmark evaluates evidence gathering and cross-referencing only. Verification remains responsible for deciding truth. The Evidence Agent remains outside the Supervisor workflow pending approval.

# Verification evaluation

`backend/evaluation/verification_evaluator.py` first runs all three prerequisite specialists and the Verification Agent using raw documents only. It opens private answer keys only after the complete verification result exists. REC-2007 and REC-2009 remain fixed holdouts.

Artifact: [verification benchmark](../artifacts/evaluations/verification/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Verification status accuracy: **10/10 (100%)**.
- Numeric verified-outstanding accuracy: **9/9 (100%)**; REC-2009 is deliberately non-numeric/non-final in ground truth.
- Deterministic financial arithmetic: **10/10 (100%)**.
- Human-escalation accuracy: **10/10 (100%)**.
- Independent evidence citation validity: **466/466 (100%)**.
- Unsupported-claim rate: **0/466 (0%)**.

Adversarial tests additionally tamper with Payment summaries, raw source text, specialist case IDs, and Contract statuses. The verifier detects those changes, rejects cross-case findings, and never promotes ambiguous payments or missing evidence into a final verified amount.

# Recovery Strategy evaluation

`backend/evaluation/recovery_strategy_evaluator.py` evaluates recommendations as of 28 August 2026. It produces specialist, verification, and strategy output before opening private recommended actions. Strategy agreement is policy-adjusted: human review is the mandatory safe precursor where the answer key suggests negotiation or escalation but Verification is unresolved.

Artifact: [strategy benchmark](../artifacts/evaluations/strategy/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Policy-compatible ground-truth strategy agreement: **10/10 (100%)**.
- Unresolved-state human-review routing: **5/5 (100%)**.
- Zero-balance demand prevention: **1/1 (100%)**.
- Verified evidence-link validity: **466/466 (100%)**.
- Human-approval/non-execution compliance: **10/10 (100%)**.
- Unsupported-claim rate: **0/466 (0%)**.

The valid-deduction case has a verified zero balance even though its private action says `COLLECT`; the safety policy correctly selects dispute resolution and blocks a demand. Similarly, unresolved holdout cases cannot negotiate or escalate automatically. These policy overrides are intentional and documented rather than hidden as exact-label matches.

# Supervisor / Orchestrator evaluation

`backend/evaluation/supervisor_evaluator.py` registers each safe raw-document manifest, runs the complete LangGraph workflow, and only then opens private expected actions. REC-2007 and REC-2009 remain fixed holdouts. Five representative chat prompts per case test minimum-tool routing for balance, recommendation rationale, evidence, missing evidence, and status.

Artifact: [Supervisor benchmark](../artifacts/evaluations/supervisor/benchmark.json)

- Development: 8 cases; holdout: 2 cases.
- Full conditional route accuracy: **10/10 (100%)**.
- Exact orchestration tool accuracy: **10/10 (100%)**.
- Lifecycle and policy-compatible strategy accuracy: **10/10 (100%)** each.
- Required event ordering: **10/10 (100%)**.
- Grounded chat tool selection: **50/50 (100%)**.
- Event and chat evidence-link validity: **1,517/1,517 (100%)**.
- Human-approval/non-execution compliance: **10/10 (100%)**.
- Unsupported evidence-link rate: **0/1,517 (0%)**.

This benchmark validates the Supervisor as Agent 7, coordinating the six specialists including Evidence.

# Final seven-agent Update 1.1 protocol

`backend/evaluation/protocol_evaluator.py` validates the approved Evidence integration and all seven agents using real specialist outputs, LangGraph routing, grounded chat, OCR, adversarial inputs, and approval events.

Artifact: [final protocol benchmark](../artifacts/evaluations/protocol/benchmark.json)

- Cross-agent handoffs: **9/9 passed**.
- Required scenarios: **8/8 passed**.
- Human-approval policy: **100%**.
- Consequential actions executed: **0**.
- Overall status: **PASS**.
